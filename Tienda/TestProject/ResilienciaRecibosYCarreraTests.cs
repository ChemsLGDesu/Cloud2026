using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using NUnit.Framework;

namespace TestProject
{
    public record ReciboOperacion(string IdOperacion, string HuellaContenido, int Precio, int SaldoResultante);

    public class GestorRetencionRecibos
    {
        private const int LimiteRecibos = 20;
        private readonly List<ReciboOperacion> _recibos = new List<ReciboOperacion>();

        public (bool aceptada, bool repetida, string error, ReciboOperacion recibo) Registrar(
            string idOp, string huella, int precio, int saldoResultante)
        {
            var existente = _recibos.FirstOrDefault(r => r.IdOperacion == idOp);
            if (existente != null)
            {
                if (existente.HuellaContenido != huella)
                    return (false, false, "idOperacion reutilizado con contenido distinto", existente);
                return (true, true, null, existente);
            }

            if (_recibos.Count >= LimiteRecibos)
                _recibos.RemoveAt(0);

            var nuevo = new ReciboOperacion(idOp, huella, precio, saldoResultante);
            _recibos.Add(nuevo);
            return (true, false, null, nuevo);
        }

        public bool Contiene(string idOp) => _recibos.Any(r => r.IdOperacion == idOp);
        public int Cantidad => _recibos.Count;
    }

    public interface IAlmacenProtegido
    {
        Task<(int version, int oro, bool inicializado)> LeerAsync();
        Task<bool> EscribirConLockAsync(int versionEsperada, int nuevoOro, bool inicializado);
    }

    public class AlmacenProtegidoEnMemoria : IAlmacenProtegido
    {
        private readonly object _gate = new object();
        private int _version = 0;
        private int _oro = 0;
        private bool _inicializado = false;

        public Task<(int version, int oro, bool inicializado)> LeerAsync()
        {
            lock (_gate) return Task.FromResult((_version, _oro, _inicializado));
        }

        public Task<bool> EscribirConLockAsync(int versionEsperada, int nuevoOro, bool inicializado)
        {
            lock (_gate)
            {
                if (_version != versionEsperada) return Task.FromResult(false);
                _version++;
                _oro = nuevoOro;
                _inicializado = inicializado;
                return Task.FromResult(true);
            }
        }
    }

    public class ResilienciaRecibosYCarreraTests
    {
        [Test]
        public void RetencionDeVeinteRecibosTieneUnLimiteExplicito()
        {
            var gestor = new GestorRetencionRecibos();
            for (int i = 0; i < 21; i++)
            {
                var res = gestor.Registrar($"id{i}", $"COMPRA_GUERRERO:{i}", 500, 1000 - i);
                Assert.That(res.aceptada, Is.True);
            }

            Assert.That(gestor.Cantidad, Is.EqualTo(20));
            Assert.That(gestor.Contiene("id0"), Is.False);
            Assert.That(gestor.Contiene("id20"), Is.True);
        }

        [Test]
        public void ReciboConservaPrecioYSaldoOriginalYRechazaOtroContenido()
        {
            var gestor = new GestorRetencionRecibos();
            var primero = gestor.Registrar("op-100", "COMPRA_GUERRERO", 500, 150);
            Assert.That(primero.aceptada, Is.True);
            Assert.That(primero.repetida, Is.False);

            var reintento = gestor.Registrar("op-100", "COMPRA_GUERRERO", 999, 0);
            Assert.That(reintento.aceptada, Is.True);
            Assert.That(reintento.repetida, Is.True);
            Assert.That(reintento.recibo.Precio, Is.EqualTo(500));
            Assert.That(reintento.recibo.SaldoResultante, Is.EqualTo(150));

            var alterado = gestor.Registrar("op-100", "COMPRA_MAGO", 1200, 0);
            Assert.That(alterado.aceptada, Is.False);
            Assert.That(alterado.error, Does.Contain("contenido distinto"));
        }

        [Test]
        public async Task InicializacionesSimultaneasConvergenSinDuplicarElSaldo()
        {
            IAlmacenProtegido almacen = new AlmacenProtegidoEnMemoria();
            var barrera = new Barrier(12);

            var tareas = Enumerable.Range(0, 12).Select(_ => Task.Run(async () =>
            {
                barrera.SignalAndWait();
                var (ver, _, init) = await almacen.LeerAsync();
                if (!init)
                    await almacen.EscribirConLockAsync(ver, 650, true);
            })).ToArray();

            await Task.WhenAll(tareas);
            var final = await almacen.LeerAsync();
            Assert.That(final.inicializado, Is.True);
            Assert.That(final.oro, Is.EqualTo(650));
            Assert.That(final.version, Is.EqualTo(1));
        }

        [Test]
        public async Task InicializadorTardioNoPisaUnaMutacionConfirmada()
        {
            IAlmacenProtegido almacen = new AlmacenProtegidoEnMemoria();

            // 1. Inicializador A lee estado vacío (version 0) y queda pausado
            var lecturaA = await almacen.LeerAsync();
            Assert.That(lecturaA.version, Is.EqualTo(0));

            // 2. Inicializador B termina (version 1, oro 650) y jugador compra Guerrero (-500 -> version 2, oro 150)
            var lecturaB = await almacen.LeerAsync();
            Assert.That(await almacen.EscribirConLockAsync(lecturaB.version, 650, true), Is.True);
            var trasCompra = await almacen.LeerAsync();
            Assert.That(await almacen.EscribirConLockAsync(trasCompra.version, 150, true), Is.True);

            // 3. Inicializador A intenta escribir tardíamente con version 0 -> rechazado por control_estado
            bool pisaTardio = await almacen.EscribirConLockAsync(lecturaA.version, 650, true);
            Assert.That(pisaTardio, Is.False);

            var final = await almacen.LeerAsync();
            Assert.That(final.oro, Is.EqualTo(150));
            Assert.That(final.version, Is.EqualTo(2));
        }
    }
}
