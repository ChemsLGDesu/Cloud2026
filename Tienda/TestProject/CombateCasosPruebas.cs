using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using Tienda;

namespace TestProject
{
    public class CombateCasosPruebas
    {
        private static List<UnidadCombate> Equipo(params (string id, int vida, int atq, int def, int vel)[] unidades) =>
            unidades.Select(u => new UnidadCombate { Id = u.id, Vida = u.vida, Ataque = u.atq, Defensa = u.def, Velocidad = u.vel }).ToList();

        [Test]
        public void Caso1_VictoriaEnUnGolpe()
        {
            var r = ModuloCombate.Simular(Equipo(("A", 100, 999, 0, 10)), Equipo(("B", 10, 1, 0, 1)), 1);
            Assert.That(r.Victoria, Is.True);
            Assert.That(r.TurnosJugados, Is.EqualTo(1));
        }

        [Test]
        public void Caso2_DerrotaEnUnGolpe()
        {
            var r = ModuloCombate.Simular(Equipo(("A", 10, 1, 0, 1)), Equipo(("B", 100, 999, 0, 10)), 1);
            Assert.That(r.Victoria, Is.False);
            Assert.That(r.TurnosJugados, Is.EqualTo(1));
        }

        [Test]
        public void Caso3_ElDanoMinimoEsUno()
        {
            var r = ModuloCombate.Simular(Equipo(("A", 5, 1, 999, 10)), Equipo(("B", 3, 1, 999, 1)), 1);
            Assert.That(r.Victoria, Is.True);
            Assert.That(r.TurnosJugados, Is.EqualTo(3));
            Assert.That(r.BattleLog.All(x => x.dano >= 1), Is.True);
        }

        [Test]
        public void Caso4_DanoQuedaEnSuRangoEsperado()
        {
            var r = ModuloCombate.Simular(Equipo(("A", 500, 12, 50, 10)), Equipo(("B", 500, 1, 9, 1)), 42);
            var golpesA = r.BattleLog.Where(x => x.atacante == "A").Select(x => x.dano).ToList();
            Assert.That(golpesA, Is.Not.Empty);
            Assert.That(golpesA.All(d => d >= 1 && d <= 5), Is.True);
        }

        [Test]
        public void Caso5_VidaRestanteNuncaEsNegativa()
        {
            var r = ModuloCombate.Simular(Equipo(("A", 100, 9999, 0, 10)), Equipo(("B", 1, 1, 0, 1)), 1);
            Assert.That(r.BattleLog.Last().vidaRestante, Is.EqualTo(0));
            Assert.That(r.EquipoRival[0].Vida, Is.GreaterThanOrEqualTo(0));
        }

        [Test]
        public void Caso6_VariosHeroesAtacanAlPrimerEnemigoVivo()
        {
            var r = ModuloCombate.Simular(
                Equipo(("A1", 100, 500, 0, 20), ("A2", 100, 500, 0, 15)),
                Equipo(("B1", 10, 1, 0, 1), ("B2", 10, 1, 0, 1)),
                1);
            Assert.That(r.BattleLog[0].atacante, Is.EqualTo("A1"));
            Assert.That(r.BattleLog[0].objetivo, Is.EqualTo("B1"));
            Assert.That(r.BattleLog[1].atacante, Is.EqualTo("A2"));
            Assert.That(r.BattleLog[1].objetivo, Is.EqualTo("B2"));
        }

        [Test]
        public void Caso7_EmpateVelocidadActuaPrimeroPropio()
        {
            var r = ModuloCombate.Simular(Equipo(("PROPIO", 100, 999, 0, 10)), Equipo(("RIVAL", 100, 999, 0, 10)), 1);
            Assert.That(r.BattleLog[0].atacante, Is.EqualTo("PROPIO"));
            Assert.That(r.Victoria, Is.True);
        }

        [Test]
        public void Limite_EquipoPropioVacio()
        {
            var r = ModuloCombate.Simular(new List<UnidadCombate>(), Equipo(("B", 100, 10, 0, 5)), 1);
            Assert.That(r.Victoria, Is.False);
            Assert.That(r.TurnosJugados, Is.EqualTo(0));
            Assert.That(r.BattleLog, Is.Empty);
        }

        [Test]
        public void Limite_EquipoRivalVacio()
        {
            var r = ModuloCombate.Simular(Equipo(("A", 100, 10, 0, 5)), new List<UnidadCombate>(), 1);
            Assert.That(r.Victoria, Is.True);
            Assert.That(r.TurnosJugados, Is.EqualTo(0));
            Assert.That(r.BattleLog, Is.Empty);
        }

        [Test]
        public void Limite_Empate_TopeDeTurnos()
        {
            var r = ModuloCombate.Simular(Equipo(("A", 500, 1, 50, 10)), Equipo(("B", 500, 1, 50, 9)), 1);
            Assert.That(r.TurnosJugados, Is.EqualTo(100));
            Assert.That(r.Victoria, Is.False);
        }

        [TestCase(0)]
        [TestCase(4)]
        [TestCase(10)]
        public void Error_ValidarEquipo_FueraDeRango(int n)
        {
            var m = ModuloCombate.ValidarEquipo(Enumerable.Repeat("H", n).ToList());
            Assert.That(m, Does.Contain($"mandaste {n}"));
        }

        [Test]
        public void Error_ValidarEquipo_NullYArmarEquipoInvalido()
        {
            Assert.That(ModuloCombate.ValidarEquipo(null), Does.Contain("mandaste 0"));

            var tabla = new Dictionary<string, UnidadCombate>
            {
                ["HEROE_GUERRERO"] = new UnidadCombate { Id = "HEROE_GUERRERO", Vida = 140, Ataque = 12, Defensa = 9, Velocidad = 8 }
            };
            var inv = new List<string> { "HEROE_GUERRERO" };

            var (_, errNoExiste) = ModuloCombate.ArmarEquipo(new List<string> { "DRAGON_FALSO" }, inv, tabla);
            Assert.That(errNoExiste, Does.Contain("inexistente"));

            var (_, errRepetido) = ModuloCombate.ArmarEquipo(new List<string> { "HEROE_GUERRERO", "HEROE_GUERRERO" }, inv, tabla);
            Assert.That(errRepetido, Does.Contain("repetido"));
        }
    }
}
