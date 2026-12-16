import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import unittest
from unittest import mock
try: import draft
except Exception: draft = None  # sin partidas en esta carpeta draft truena al importar


def g(champ, opp, **k): return dict(win=True, champ=champ, pos="MIDDLE", opp=opp, **k)


@unittest.skipIf(draft is None, "sin partidas")
class ReglasRival(unittest.TestCase):  # nota del usuario: reglas del matchup, no iguales contra todos
    def correr(self, games, master=None, clase=None):
        with mock.patch.object(draft, "games", games), mock.patch.object(draft, "_clase", lambda c: clase(c) if clase else None):
            return draft.reglas_rival("Sylas", "MIDDLE", "Zed", master)

    def test_cascada_tu_campeon_luego_cualquiera(self):
        base = [g("Sylas", "Ahri", muertes6=0, cs14=5) for _ in range(20)]
        r = self.correr(base + [g("Sylas", "Zed", muertes6=2, cs14=5) for _ in range(5)])
        self.assertEqual((r["de"], [x["campo"] for x in r["reglas"]], r["reglas"][0]["pista"]), ("con Sylas contra Zed", ["muertes6"], False))
        self.assertIn("· 5 partidas", r["reglas"][0]["dato"])
        r = self.correr(base + [g("Sylas", "Zed", muertes6=2)] * 4 + [g("Ekko", "Zed", muertes6=2)])
        self.assertEqual(r["de"], "contra Zed")

    def test_cs_arriba_del_rival_no_es_regla(self):  # +4 contra tu media +10: sigues arriba de él, no «sueles ir abajo»
        r = self.correr([g("Sylas", "Ahri", cs14=10) for _ in range(20)] + [g("Sylas", "Zed", cs14=4) for _ in range(6)])
        self.assertIsNone(r)

    def test_clase_y_master(self):
        base = [g("Sylas", "Ahri", muertes6=0) for _ in range(20)]
        r = self.correr(base + [g("Sylas", "Talon", muertes6=2) for _ in range(10)], clase=lambda c: "Assassin" if c in ("Zed", "Talon") else "Mage")
        self.assertEqual(r["de"], "contra asesinos")
        m = {"rival": "Zed", "n": 140, "ventanas": [{"nom": "1-3", "pct": 40, "lado": "el"}, {"nom": "6-8", "pct": 50, "lado": None}]}
        r = self.correr(base, master=m)
        self.assertEqual((r["fuente"], len(r["reglas"])), ("Master+", 1))
        self.assertIn("Zed gana 60 %", r["reglas"][0]["dato"])
        self.assertIsNone(self.correr(base))

    def test_dato_sin_ordenes(self):  # en partida solo datos (Riot); los consejos son para champ select
        r = self.correr([g("Sylas", "Ahri", muertes6=0, nivel6=0, cs14=0) for _ in range(20)] + [g("Sylas", "Zed", muertes6=2, nivel6=-1, cs14=-9) for _ in range(5)])
        self.assertEqual(len(r["reglas"]), 2)
        for x in r["reglas"]:
            for t in (x["dato"], x["corto"]):
                self.assertNotRegex(t.lower(), r"\b(juega|busca|evita|llega|cuida|prioriza|no )")
                self.assertLessEqual(len(x["corto"]), 34)  # el renglón de la franja


class FaseFranja(unittest.TestCase):
    def test_dato_del_rival_al_empezar_la_fase(self):
        import momentos
        g = {"plan": {"fases": {}}, "contra": {"reglas": [{"campo": "cs14", "minuto": "14", "corto": "CS al 14 vs él -5 · media +3"}]}}
        e = momentos.nuevo(); e.setdefault("fases", [])
        self.assertEqual(momentos._fase(e, g, 365), "CS al 14 vs él -5 · media +3")
        self.assertIsNone(momentos._fase(e, g, 370))  # una vez por fase


if __name__ == "__main__": unittest.main()
