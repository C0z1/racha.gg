import pathlib as _p, sys as _s; _s.path.insert(0, str(_p.Path(__file__).resolve().parent.parent / "scripts"))  # la app vive en scripts/
"""«Otro campeón» en Selección: cualquier campeón contra tu rival, aunque no sea de tu pool (historial, matchup y build)."""
import http.client, http.server, json, os, threading, unittest
from unittest import mock

AQUI = _p.Path(__file__).resolve().parent.parent / "scripts"
if not (_p.Path(os.environ.get("DATOS_DIR") or AQUI.parent / "datos" / "raw") / "perfil.json").exists():
    os.environ["DATOS_DIR"] = str(AQUI / "fixtures" / "datos")  # clon nuevo: una partida mínima para que draft.py importe
import builds, companion_web as w, draft


def g(champ, win, opp="Zed", pos="MIDDLE"):
    return {"champ": champ, "win": win, "opp": opp, "pos": pos, "enemies": {opp}}


class Historial(unittest.TestCase):
    def test_fuera_del_pool_y_contra_el_rival(self):
        js = [g("Teemo", True), g("Teemo", False, "Ahri"), g("Teemo", True, pos="TOP"), g("Ahri", True)]
        with mock.patch.object(draft, "games", js):
            self.assertEqual(draft.historial("Teemo", "MIDDLE", "Zed"), {"rol": [1, 2], "vs": [1, 1]})
            self.assertEqual(draft.historial("teemo", "MIDDLE"), {"rol": [1, 2], "vs": [0, 0]})  # sin rival
            self.assertEqual(draft.historial("Zeri", "MIDDLE", "Zed"), {"rol": [0, 0], "vs": [0, 0]})  # nunca lo jugaste

    def test_lista_de_campeones_por_nombre(self):
        datos = {"data": {"MonkeyKing": {"id": "MonkeyKing", "name": "Wukong"}, "Ahri": {"id": "Ahri", "name": "Ahri"}}}
        with mock.patch.object(builds, "get", side_effect=[["16.24.1"], datos]):
            self.assertEqual(builds.campeones(), [["Ahri", "Ahri"], ["MonkeyKing", "Wukong"]])


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), w.H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls): cls.srv.shutdown(); cls.srv.server_close()

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=5)
        try: c.request("GET", path); r = c.getresponse(); return r.status, r.read()
        finally: c.close()

    def test_ficha_de_cualquiera(self):
        b = {"fuente": "riot", "runa": ["Electrocutar", None], "pagina_ids": [1]}
        with mock.patch.object(draft, "games", [g("Teemo", True)]), mock.patch.object(w.gui, "ajeno", return_value=False), \
                mock.patch.object(w, "build_para", return_value=b), mock.patch("matchups.para_ficha", return_value=None):
            st, cuerpo = self.get("/api/ficha?champ=Teemo&pos=MIDDLE&rival=Kai%27Sa")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(cuerpo), {"champ": "Teemo", "pos": "MIDDLE", "rival": "Kai'Sa", "tu": {"rol": [1, 1], "vs": [0, 0]}, "matchup": None, "build": b})

    def test_cuenta_ajena_no_muestra_historial(self):
        with mock.patch.object(w.gui, "ajeno", return_value=True), mock.patch.object(w, "build_para", return_value=None):
            st, cuerpo = self.get("/api/ficha?champ=Teemo&pos=TOP")
        self.assertEqual((st, json.loads(cuerpo)["tu"]), (200, None))

    def test_entradas_raras(self):
        for q in ("champ=Te/emo&pos=MIDDLE", "champ=Teemo&pos=MID", "champ=Teemo&pos=TOP&rival=" + "x" * 40, "champ=&pos=TOP"):
            self.assertEqual(self.get("/api/ficha?" + q)[0], 400, q)

    def test_campeones_sin_data_dragon(self):
        with mock.patch.object(builds, "campeones", side_effect=OSError):
            self.assertEqual(self.get("/api/campeones"), (200, b"[]"))


if __name__ == "__main__":
    unittest.main()
