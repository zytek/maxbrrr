import pytest
import regrade_applications as base
import review_interactions as review

from maxbrrr import app_cases, application


def test_revised_steps():
    for case, rules in review.RULES.items():
        old, revised = app_cases.probes(case), review.probes(case)
        assert list(old) == list(revised)
        assert {k for k in old if old[k] != revised[k]} == set(rules)


browser = pytest.mark.skipif(not application.ready(), reason="requires pinned Lima Chromium")


@browser
async def test_no_route_only():
    case = review.WAREHOUSE
    source = app_cases.reference(case)
    dash = source.replace("remaining:path.length", "remaining:path.length||'-'")
    assert not all((await base.render(dash.encode(), app_cases.probes(case))).values())
    for page in [source, dash]:
        assert all((await base.render(page.encode(), review.probes(case))).values())
    for faulty in ["'-'", "path.length||1", "path.length===4?'-':path.length"]:
        page = source.replace("remaining:path.length", "remaining:" + faulty)
        assert not all((await base.render(page.encode(), review.probes(case))).values())
    assert not all(
        (await base.render(app_cases.partial(case).encode(), review.probes(case))).values()
    )


@browser
async def test_entire_network_interaction():
    case = review.NETWORK
    source = app_cases.reference(case)
    select = """const edge=pair(selected,name);
    selected='';
    el('weight').value=graph[edge]||0;
    el('weight').onchange=()=>{
    const cost=el('weight').valueAsNumber;"""
    start = source.index("const edge=pair(selected,name)")
    end = source.index("if(cost===0)", start)
    pair_first = (source[:start] + select + source[end:]).replace(
        "render()\n  };", "render()\n    };\n  };"
    )
    assert not all((await base.render(pair_first.encode(), app_cases.probes(case))).values())
    assert all((await base.render(pair_first.encode(), review.probes(case))).values())
    for faulty in [
        pair_first.replace("cost<best", "best===Infinity"),
        pair_first.replace("cost<=20", "cost<=21"),
        pair_first.replace("delete graph[edge]", "graph[edge]=1"),
    ]:
        assert not all((await base.render(faulty.encode(), review.probes(case))).values())


def test_live_rules_match_offline_review():
    for case in app_cases.CASES:
        offline = review.probes(case) if case in review.RULES else base.probes(case)
        assert app_cases.reviewed_probes(case) == offline
