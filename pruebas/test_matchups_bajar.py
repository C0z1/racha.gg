import pathlib as _p, sys as _s; _s.path.insert(0, str(_p.Path(__file__).resolve().parent.parent / "scripts"))  # la app vive en scripts/
"""Matchups Master+ repartidos por el backend: el admin sube, el amigo sin key baja sin pisar lo que rastreó él."""
import json, tempfile, unittest
from unittest import mock

import builds, matchups

M = {"n": 150, "wr": 0.5}


class Repartir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); f = _p.Path(self.tmp.name) / "matchups.json"
        self.p = [mock.patch.object(matchups, "SALIDA", f), mock.patch.object(matchups, "META", f.parent)]
        for x in self.p: x.start()
        self.f = f

    def tearDown(self):
        for x in self.p: x.stop()
        self.tmp.cleanup()

    def test_bajar_mezcla_sin_pisar_lo_propio(self):
        self.f.write_text(json.dumps({"Zeri|BOTTOM|Caitlyn": {"n": 300, "propio": True}, "_parches": ["16.24"]}), encoding="utf-8")
        del_backend = [{"clave": "Zeri|BOTTOM|Caitlyn", "ts": 5, "datos": M}, {"clave": "Zeri|BOTTOM|Jinx", "ts": 5, "datos": M},
                       {"clave": "_parches", "ts": 5, "datos": ["16.23"]}, {"clave": "roto", "ts": 5, "datos": "x"}]
        with mock.patch.object(builds, "_backend", return_value=del_backend):
            self.assertEqual(matchups.bajar(), 1)
            self.assertEqual(matchups.bajar(), 0)  # ya al día
        d = json.loads(self.f.read_text(encoding="utf-8"))
        self.assertTrue(d["Zeri|BOTTOM|Caitlyn"]["propio"]); self.assertEqual(d["Zeri|BOTTOM|Jinx"], M)
        self.assertEqual(d["_parches"], ["16.24"])  # los parches propios mandan
        self.assertEqual(matchups.guardado("Zeri", "BOTTOM", "Jinx", self.f), M)

    def test_bajar_sin_red_no_rompe(self):
        with mock.patch.object(builds, "_backend", side_effect=OSError):
            self.assertEqual(matchups.bajar(), 0)
        self.assertFalse(self.f.exists())

    def test_subir_solo_los_que_pasan_el_minimo_en_lotes(self):
        d = {f"Zeri|BOTTOM|R{chr(65 + i)}": M for i in range(25)} | {"Zeri|BOTTOM|Poco": {"n": 3}, "_parches": ["16.24"]}
        self.f.write_text(json.dumps(d), encoding="utf-8")
        with mock.patch.object(builds, "_backend") as be:
            self.assertEqual(matchups.subir(), 25)
        lotes = [c.args[2] for c in be.call_args_list]
        self.assertEqual([len(x) for x in lotes], [20, 6]); self.assertNotIn("Zeri|BOTTOM|Poco", lotes[0] | lotes[1])


if __name__ == "__main__":
    unittest.main()
