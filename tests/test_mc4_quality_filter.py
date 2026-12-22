import pytest
from transfer_vs_relearning.corpora.vngrs.mc4_quality_filter import quality_reasons, RULE_IDS


@pytest.mark.parametrize("text", [
    "SEO, arama motorlarının nasıl çalıştığını inceler. Makalede bahis reklamlarının sorunları tartışılıyor.",
    "Mahkeme, cinayet haberinde açıklanan olayla ilgili yeni karar verdi.",
    "Escort reklamlarının internetteki yayılımı hakkında araştırma yayımlandı.",
    "TripAdvisor yorumlarına göre otel çalışanları çok yardımseverdi.",
    "Kısa sarkaç çubuklu modül ile dalgalar gösterilir. Titreşim jeneratörü ideal bir aksesuardır.",
    "Her çiçek bir gün solup gider. Her aşk bir gün yaşanır biter.",
    "Digiturk müşteri hizmetleri açıklama yaptı; abonelik fiyatları değişti.",
    "İkili seçenekleri para kazanmak için nasıl kullandığını soran okuyucuya finansal riskler anlatıldı.",
])
def test_keeps_legitimate_topics_and_single_keywords(text):
    assert quality_reasons(text) == []


@pytest.mark.parametrize("text,rule", [
    ("Bağlamı olmayan bir İstanbul escort sevgisi cümlesi.", RULE_IDS[0]),
    ("Escort seçimlerinde erkeğin özel seks saatleri. Bir escort ile anal görüşmeler.", RULE_IDS[0]),
    ("ikili seçenekleri para kazanmak için nasıl x ikili seçenekleri para kazanmak için nasıl", RULE_IDS[1]),
    ("TripAdvisor güncellenmiş bilgileri görmek için yakınlaştırın. Gönderim kuralları. Sorulan tipik sorular.", RULE_IDS[2]),
    (("Digiturk Küçükgökçeli servis abonelik iletişim müşteri. " * 8), RULE_IDS[3]),
])
def test_explicit_narrow_patterns_have_stable_reasons(text, rule):
    assert quality_reasons(text) == [rule]


def test_case_whitespace_normalization_and_overlapping_reasons():
    assert quality_reasons("İSTANBUL\nESCORT") == [RULE_IDS[0]]
    text = "İstanbul escort. " + "ikili seçenekleri para kazanmak için nasıl " * 2
    assert quality_reasons(text) == list(RULE_IDS[:2])
