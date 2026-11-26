from __future__ import annotations

from datetime import date

import pytest

from devilfx import pdf_listagem
from tests import exemplo_latas


def _texto(caminho):
    from pypdf import PdfReader

    return [p.extract_text() for p in PdfReader(str(caminho)).pages]


def test_listagem_reproduz_o_exemplo_da_festa_das_latas(base, tmp_path):
    exemplo_latas.criar(4)
    destino = pdf_listagem.gerar_listagem(4, tmp_path / "latas.pdf", incluir_resumo=False)
    paginas = _texto(destino)
    assert len(paginas) == 7  # capa + 6 artistas
    assert "FESTA DAS LATAS" in paginas[0] and "1 A 4 DE OUTUBRO DE 2026" in paginas[0]
    kura = paginas[1]
    for esperado in ["KURA", "4 x MAGICFX® ECO2JET", "4 x MAGICFX® ECO2JET Fluid 5L", "6 x MAGICFX® FLAMEBLAZER",
                     "4 x MAGICFX® STADIUMSHOT III", "4 disparos confetis brancos",
                     "4 disparos serpentinas branco / multicolor", "Biodegradável e ignífugo", "PÁG. 2 / 7"]:
        assert esperado in kura, esperado
    assert kura.index("ECO2JET") < kura.index("FLAMEBLAZER") < kura.index("STADIUMSHOT")
    assert kura.index("serpentinas") < kura.index("Biodegradável")
    assert "WET BED GANG" in paginas[2] and "ECO2JET" not in paginas[2]
    assert "RICHIE CAMPBELL" in paginas[4] and "Sem equipamento" in paginas[4]
    assert "1 disparo streamers brancos" in paginas[6]


def test_resumo_por_dia_e_sem_artistas(base, tmp_path):
    with pytest.raises(ValueError):
        pdf_listagem.gerar_listagem(4, tmp_path / "vazio.pdf")
    exemplo_latas.criar(4)
    paginas = _texto(pdf_listagem.gerar_listagem(4, tmp_path / "r.pdf", incluir_capa=False))
    assert len(paginas) == 6 + 4
    dia2 = paginas[7]
    assert "WET BED GANG, DJ PABLU" in dia2
    assert "5 x MAGICFX® FLAMEBLAZER" in dia2  # máximo do dia, não a soma
    assert "9 x MAGICFX® Flame Fluid" in dia2  # consumíveis somam


def test_intervalo_datas():
    f = pdf_listagem.intervalo_datas
    assert f(date(2026, 10, 1), date(2026, 10, 4)) == "1 a 4 de outubro de 2026"
    assert f(date(2026, 9, 30), date(2026, 10, 2)) == "30 de setembro a 2 de outubro de 2026"
    assert f(date(2026, 12, 19), None) == "19 de dezembro de 2026"
