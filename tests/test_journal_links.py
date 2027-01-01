from game.journal_links import mentioned_known_people


def test_journal_links_only_people_named_in_observed_events():
    relationships = [
        {"name": "Lin", "profession": "Merchant"},
        {"name": "Mei", "profession": "Doctor"},
        {"name": "Rin", "profession": "Guard"},
    ]

    matches = mentioned_known_people(
        ["Lin warned me about the eastern road.", "I thanked MEI for her help."],
        relationships,
    )

    assert [person["name"] for person in matches] == ["Lin", "Mei"]


def test_journal_person_matching_respects_name_boundaries():
    relationships = [
        {"name": "Ann", "profession": "Scholar"},
        {"name": "Annette", "profession": "Farmer"},
    ]

    matches = mentioned_known_people(
        ["Annette delivered the harvest."],
        relationships,
    )

    assert [person["name"] for person in matches] == ["Annette"]


def test_journal_does_not_link_people_without_observed_text():
    relationships = [
        {"name": "Lin", "profession": "Merchant"},
        {"name": "", "profession": "Unknown"},
    ]

    assert mentioned_known_people([], relationships) == []
    assert mentioned_known_people(["A quiet day passed."], relationships) == []
