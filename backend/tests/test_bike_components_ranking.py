"""Unit tests for Bike-Components relevance scoring and noise filtering."""

from app.adapters.bike_components import rank_and_filter_cards, score_card_relevance


def test_coil_spring_ranking_drops_unrelated_shoes_and_prioritizes_stroke() -> None:
    cards = [
        {
            "title": "RockShox Vivid Coil Ultimate RC2T Rear Shock (w/o Coil)",
            "url": "https://www.bike-components.com/en-eu/p/vivid-coil-ultimate-1",
            "price_text": "€359.00",
        },
        {
            "title": "adidas Cycling Velosamba Leather cycling shoes",
            "url": "https://www.bike-components.com/en-eu/p/velosamba-2",
            "price_text": "€98.99",
        },
        {
            "title": "RockShox Steel spring for metric dampers 151 mm for 57.5 - 65 mm stroke",
            "url": "https://www.bike-components.com/en-eu/p/steel-spring-151-mm-for-575-65-mm-stroke-56984",
            "price_text": "€23.99",
        },
        {
            "title": "RockShox Steel spring for metric shocks 174 mm for 67.5 - 75 mm stroke",
            "url": "https://www.bike-components.com/en-eu/p/steel-spring-174-mm-for-675-75-mm-stroke-56986",
            "price_text": "€21.99",
        },
    ]
    ranked = rank_and_filter_cards("rockshox coil spring 57.5-65", cards, limit=5)
    titles = [c["title"] for c in ranked]
    assert titles[0] == "RockShox Steel spring for metric dampers 151 mm for 57.5 - 65 mm stroke"
    assert all("Velosamba" not in t for t in titles)


def test_shimano_cn_hg701_ranks_chain_above_generic_pads() -> None:
    cards = [
        {
            "title": "Shimano B05S-RX Brake Pads",
            "url": "https://www.bike-components.com/en-eu/p/b05s-rx-brake-pads-1",
            "price_text": "€5.99",
        },
        {
            "title": "Shimano Ultegra / XT / E-Bike CN-HG701-11 11-speed Chain",
            "url": "https://www.bike-components.com/en-eu/p/ultegra-xt-e-bike-cn-hg701-11-11-speed-chain-44481",
            "price_text": "€28.99",
        },
    ]
    ranked = rank_and_filter_cards("Shimano CN-HG701", cards, limit=5)
    assert ranked[0]["title"] == "Shimano Ultegra / XT / E-Bike CN-HG701-11 11-speed Chain"


def test_gp5000_compact_token_extracts_5000_and_28() -> None:
    spec_hits, total_hits = score_card_relevance(
        "Continental GP5000 28mm",
        'Continental Grand Prix 5000 28" Folding Tyre',
        "https://www.bike-components.com/en-eu/p/grand-prix-5000-28",
    )
    assert spec_hits == 2
    assert total_hits >= 3
