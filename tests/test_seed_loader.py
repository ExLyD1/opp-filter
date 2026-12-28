from pathlib import Path

from scripts.seed import ROOT, load_handles_from_text

EXPECTED_HANDLES = [
    "Job_IT_Junior",
    "IT_v_UA",
    "Mozhlyvosti",
    "dou_kyiv_events",
    "alternative_v",
    "univwork",
    "vstile_digital",
    "internsgo",
    "nonformalO",
    "aiesec_ua",
    "careerhub",
    "GrantUP",
    "euroquizz",
    "internationalyouthopportunities",
    "studway_ua",
    "ideaskatantseva",
    "enlight_hub",
    "capabilitiesO",
    "youthcouncilmfaua",
    "ProsvitaUA",
    "austrianstudycenter",
    "ontherecord",
    "alwaysinomniaparatus",
    "ngostella",
    "grantsua",
    "possibilitieswithoutlimits",
    "skyspark1opportunities",
    "interesting_opportunities",
    "vklchs",
    "tviyspace",
    "esnkyiv",
    "Yeas_opportunities",
    "leadlistt",
    "meetings_for_children",
    "happymonday_start",
    "osvita_vdoma",
    "eypua",
    "uagrants",
    "grantovyphishky",
    "grants_here",
    "interclubua",
    "violletdreams",
    "mydevelopmentspace",
    "erasmusplusprojects",
    "unicompass",
    "Kat_4_U",
    "NBFUoff",
    "tagmeproject",
    "stayontopua",
    "kukukakaaa",
    "Rakhimoff_Amir",
    "persh1channel",
    "Genesis_Academy",
    "mediaplatforma",
    "VolunteerCountry",
    "developmentngo",
    "ual_ua",
    "stud_knu",
    "events_ua",
    "jas_ukraine",
    "Kvadratvnua",
    "genderindetail",
    "houseofeurope",
    "active_generation",
    "fri_ua",
    "gurtrc",
    "STUDPOINT",
    "deeds4kids",
    "uforyouth_unicef",
    "abitblog",
    "NFE4Y",
    "studfreedom",
    "litcentr",
    "educationusaukraine",
    "FainaMolod",
    "doliaeducation",
    "GlobalCareerHub",
]


def test_text_loader(tmp_path: Path):
    path = tmp_path / "channels_pack.txt"
    path.write_text(
        "# comment\n\n@AlphaChan\nhttps://t.me/BetaChan\nt.me/AlphaChan\nGammaChan\n",
        encoding="utf-8",
    )
    assert load_handles_from_text(path) == ["AlphaChan", "BetaChan", "GammaChan"]


def test_channels_pack_has_exactly_the_listed_handles():
    path = ROOT / "channels_pack.txt"
    handles = load_handles_from_text(path)
    assert handles == EXPECTED_HANDLES
    assert len(handles) == 77
    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert lines == EXPECTED_HANDLES


def test_seed_does_not_import_prototype():
    source = (ROOT / "scripts" / "seed.py").read_text(encoding="utf-8")
    assert "prototype" not in source
