import pathlib as _p, sys as _s; _s.path.insert(0, str(_p.Path(__file__).resolve().parent.parent / "scripts"))  # la app vive en scripts/
"""Patch notes: leer la nota de Riot (con la estructura de leagueoflegends.com), quedarse con lo que te afecta y no romper
si el HTML cambia. HTML de ejemplo escrito a mano, sin copiar notas reales."""
import json, tempfile, unittest
from unittest import mock

import builds, parche


def bloque(nombre, contexto, *cambios):
    lis = "".join(f"<li><strong>{c}</strong> : 1 &rArr; <strong>2</strong></li>" for c in cambios)
    return (f'<div class="patch-change-block white-stone"><div><h3 class="change-title" id="patch-x"><a href="#">{nombre}</a></h3>'
            f'<blockquote class="blockquote context"><p>{contexto} Segunda frase que no va.</p></blockquote><ul>{lis}</ul></div></div>')


NOTA = ('<html><h2 id="patch-patch-highlights">Lo más destacado</h2><div class="patch-change-block"><h3 class="change-title">Aspectos</h3></div>'
        '<h2 id="patch-champions">Campeones</h2>' + bloque("Ekko", "Ekko gana demasiado.", "Maná", "Vida", "Armadura")
        + bloque("Kai&#x27;Sa", "Kai'Sa domina.", "Daño") + bloque("Leona", "Leona aguanta mucho.", "Armadura")
        + '<h2 id="patch-items">Objetos</h2>' + bloque("Guantelete del Hijo del Hielo", "Mejora.", "Aceleración")
        + '<h2 id="patch-bugfixes-and-qol-changes">Errores</h2>' + bloque("Ekko", "Un error visual.", "Arreglo") + '</html>')
TAGS = '<a href="/es-mx/news/game-updates/league-of-legends-patch-26-24-notes/">26.24</a><a href="/es-mx/news/game-updates/league-of-legends-patch-26-23-notes/">'


class Leer(unittest.TestCase):
    def test_enlace_al_mas_nuevo(self):
        self.assertEqual(parche.enlace(TAGS), (parche.SITIO + "/es-mx/news/game-updates/league-of-legends-patch-26-24-notes/", "26.24"))
        self.assertIsNone(parche.enlace("<html>sin notas</html>"))

    def test_bloques_con_seccion_contexto_y_dos_cambios(self):
        cs = parche.notas(NOTA)
        self.assertEqual([(c["seccion"], c["nombre"]) for c in cs],
                         [("otros", "Aspectos"), ("campeones", "Ekko"), ("campeones", "Kai'Sa"), ("campeones", "Leona"), ("objetos", "Guantelete del Hijo del Hielo"), ("otros", "Ekko")])
        ekko = cs[1]
        self.assertEqual(ekko["contexto"], "Ekko gana demasiado.")  # solo la primera frase
        self.assertEqual(ekko["detalle"], ["Maná: 1 ⇒ 2", "Vida: 1 ⇒ 2"])  # hasta dos cambios, sin espacio antes de «:»

    def test_html_que_no_se_entiende(self):
        self.assertEqual(parche.notas("<html><div>otra estructura</div></html>"), [])

    def test_lo_que_te_afecta(self):
        r = parche.relevantes(parche.notas(NOTA), campeones=["Ekko"], rivales=["KaiSa"], items=["Guantelete del Hijo del Hielo"])
        self.assertEqual([(c["nombre"], c["por"]) for c in r],
                         [("Ekko", "tu campeón"), ("Kai'Sa", "tu rival frecuente"), ("Guantelete del Hijo del Hielo", "ítem de tus builds")])  # el Ekko de «errores» no


class Ultimo(unittest.TestCase):
    def test_una_lectura_por_parche_y_sin_red_usa_lo_guardado(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(parche, "CACHE", _p.Path(d)):
            with mock.patch.object(parche, "_bajar", side_effect=[TAGS, NOTA]) as b:
                u = parche.ultimo(ahora=1000)
            self.assertEqual((u["parche"], len(u["cambios"])), ("26.24", 6)); self.assertEqual(b.call_count, 2)
            with mock.patch.object(parche, "_bajar", side_effect=OSError) as b:  # 7 h después y sin red: lo guardado
                self.assertEqual(parche.ultimo(ahora=1000 + 7 * 3600)["parche"], "26.24")

    def test_nota_rota_deja_solo_el_enlace_y_se_reintenta(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(parche, "CACHE", _p.Path(d)):
            with mock.patch.object(parche, "_bajar", side_effect=[TAGS, "<html>cambió</html>"]):
                u = parche.ultimo(ahora=1000)
            self.assertEqual(u["cambios"], []); self.assertTrue(u["url"].endswith("26-24-notes/"))
            self.assertFalse((_p.Path(d) / "parche-26.24.json").exists())  # vacío no se guarda: la próxima vez se vuelve a leer


if __name__ == "__main__":
    unittest.main()
