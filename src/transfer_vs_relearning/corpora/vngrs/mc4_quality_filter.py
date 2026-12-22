"""Narrow, deterministic document exclusion; not a general quality classifier."""
import re
from collections import Counter
from .d0_mc4_preparation import _normalize

POLICY_VERSION = "mc4-narrow-quality-v1"
RULE_IDS = ("Q1_ADULT_COMMERCIAL_SPAM", "Q2_REPEATED_KEYWORD_STUFFING",
            "Q3_TRIPADVISOR_NAVIGATION", "Q4_REPEATED_DIGITURK_SERVICE_AD")


def quality_reasons(text):
    t = re.sub(r"\s+", " ", _normalize(text))
    reasons = []
    escort = len(re.findall(r"\bescort\b", t))
    city_ad = bool(re.search(r"\b(?:istanbul|ankara|izmir|antalya|bursa) escort\b", t))
    sales = sum(bool(re.search(r"\b" + x + r"\b", t)) for x in ("seks", "anal", "görüşmeler", "geceler", "erkeğin"))
    if escort and (city_ad or (escort >= 2 and sales >= 2)):
        reasons.append(RULE_IDS[0])
    if t.count("ikili seçenekleri para kazanmak için nasıl") >= 2:
        reasons.append(RULE_IDS[1])
    ui = ("güncellenmiş bilgileri görmek için yakınlaştırın", "gönderim kuralları",
          "sorulan tipik sorular", "sorularınıza yeni yanıtlar gönderildiğinde haberdar olun")
    if "tripadvisor" in t and sum(x in t for x in ui) >= 3:
        reasons.append(RULE_IDS[2])
    # This domain-specific service-ad rule does not exclude ordinary advertising.
    brand = t.replace("digitürk", "digiturk")
    bigrams = Counter(re.findall(r"\bdigiturk\s+([a-zçğıöşü-]+)\b", brand))
    commerce = sum(x in brand for x in ("abonelik", "abone", "müşteri", "iletişim", "servis"))
    if len(re.findall(r"\bdigiturk\b", brand)) >= 8 and max(bigrams.values(), default=0) >= 5 and commerce >= 3:
        reasons.append(RULE_IDS[3])
    return reasons
