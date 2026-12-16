import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import unittest
from unittest import mock
import builds

RR = [{"id": 8100, "name": "Dominación", "icon": "perk-images/Styles/7200_Domination.png",
       "slots": [{"runes": [{"id": 8112, "name": "Electrocutar", "icon": "perk-images/Styles/Domination/Electrocute/Electrocute.png",
                             "shortDesc": "Golpear a un campeón con <b>3 ataques</b> distintos inflige daño adaptable. Segunda frase."}]}]}]


class RunasInfo(unittest.TestCase):  # nota del usuario: íconos e info de las runas, y el porqué del estilo de juego
    def setUp(self):
        self.p = mock.patch.object(builds, "get", side_effect=lambda url, **k: ["16.1.1"] if "versions" in url else RR); self.p.start()
    def tearDown(self): self.p.stop()

    def test_sin_html_primera_frase_e_icono(self):
        i = builds.runas_info()
        self.assertEqual(i[8112]["corto"], "Golpear a un campeón con 3 ataques distintos inflige daño adaptable.")
        self.assertEqual(i[8100]["corto"], "daño explosivo y acceso al objetivo")
        self.assertTrue(i[8112]["icon"].endswith("Electrocute.png"))

    def test_plan_solo_con_datos(self):
        import companion_web as w
        with mock.patch("matchups.vivo", return_value={"n": 140, "ventanas": [{"nom": "1-3", "lado": "tu"}, {"nom": "6-8", "lado": "el"}, {"nom": "9-10", "lado": None}]}):
            r = w.explicar_runas([8112, 9999], [8100, 8200], "Zed", "MIDDLE", "Ahri")
        self.assertEqual([x["id"] for x in r["runas"]], [8112])  # una runa desconocida no se inventa
        self.assertEqual(r["plan"][0], "Dominación (daño explosivo y acceso al objetivo).")  # 8200 no está en la prueba
        self.assertIn("Electrocutar: Golpear", r["plan"][1])
        self.assertIn("En Master+ (140 partidas), tu ventana es el nivel 1-3 y la de Ahri el nivel 6-8.", r["plan"])
        with mock.patch("matchups.vivo", return_value=None):
            self.assertEqual(len(w.explicar_runas([], [None, None], "Zed", "MIDDLE", None)["plan"]), 0)

    def test_ruta_de_icono_valida(self):
        import companion_web as w, re
        self.assertTrue(re.fullmatch(r"/img/(perk)/(\d{1,5})\.png", "/img/perk/8112.png"))
        self.assertIsNone(re.fullmatch(r"/img/(perk)/(\d{1,5})\.png", "/img/perk/../x.png"))
        with mock.patch.object(builds, "runas_info", return_value={8112: {"icon": "../../etc/x.png"}}):
            self.assertIsNone(w.imagen("perk", "8112"))  # un icon raro no sale a la red


if __name__ == "__main__": unittest.main()
