import pathlib as _p, sys as _s; _s.path.insert(0, str(_p.Path(__file__).resolve().parent.parent / "scripts"))  # la app vive en scripts/
"""Panel pegado al cliente de LoL: dónde va y cuándo se ve (funciones puras, sin ventanas)."""
import unittest

import anclar

AREA = (0, 0, 1920, 1040)  # área de trabajo de un monitor 1080p (sin la barra de tareas)


class Lugar(unittest.TestCase):
    def test_a_la_derecha_si_cabe(self):
        self.assertEqual(anclar.lugar((200, 100, 1480, 820), AREA, 440), (1480, 100, 440, 720))

    def test_a_la_izquierda_si_a_la_derecha_no_cabe(self):
        self.assertEqual(anclar.lugar((600, 100, 1880, 820), AREA, 440), (160, 100, 440, 720))

    def test_encima_del_costado_si_no_cabe_en_ningun_lado(self):  # cliente maximizado o 1600×900 en 1080p centrado
        self.assertEqual(anclar.lugar((0, 0, 1920, 1040), AREA, 440), (1480, 0, 440, 1040))

    def test_segundo_monitor_a_la_izquierda_y_150_por_ciento(self):  # coordenadas negativas y panel escalado
        self.assertEqual(anclar.lugar((-2700, 100, -1200, 1180), (-2880, 0, 0, 1560), 660), (-1200, 100, 660, 1080))

    def test_cliente_que_se_sale_del_monitor_se_recorta_al_area(self):
        self.assertEqual(anclar.lugar((100, -50, 1380, 1100), AREA, 440), (1380, 0, 440, 1040))


class Visible(unittest.TestCase):
    def test_solo_con_el_cliente_o_el_panel_al_frente(self):
        self.assertTrue(anclar.visible(True, False, 10, 10, 20))
        self.assertTrue(anclar.visible(True, False, 20, 10, 20))  # escribiendo en el buscador del panel
        self.assertFalse(anclar.visible(True, False, 30, 10, 20))  # otro programa al frente: no lo tapa
        self.assertFalse(anclar.visible(True, True, 10, 10, 20))  # cliente minimizado
        self.assertFalse(anclar.visible(False, False, 10, None, 20))  # sin cliente


if __name__ == "__main__":
    unittest.main()
