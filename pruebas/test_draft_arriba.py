import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import re, unittest

WEB = (pathlib.Path(__file__).resolve().parents[1] / "scripts" / "web" / "index.html").read_text(encoding="utf-8")


class DraftArriba(unittest.TestCase):  # nota del usuario: el draft en tiempo real debe verse en Selección (y en el panel)
    def test_tablero_antes_que_tu_pick(self):
        f = re.search(r"function champSelect\(s\) \{.*?\n\}", WEB, re.S).group(0)
        self.assertIn("cab + t + m", f)

    def test_reloj_baja_sin_repintar(self):
        self.assertIn('id="cs-reloj" data-fin=', WEB)
        self.assertIn('getElementById("cs-reloj"); if (cs) cs.textContent = mmss(+cs.dataset.fin)', WEB)


if __name__ == "__main__": unittest.main()
