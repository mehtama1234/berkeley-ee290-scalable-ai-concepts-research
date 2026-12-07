from scripts.check_compose_loopback import find_governance_mount_problems, find_non_loopback_bindings, find_readiness_problems


def test_compose_ports_accept_explicit_ipv4_and_ipv6_loopback():
    config = {
        "services": {
            "api": {"ports": [{"host_ip": "127.0.0.1", "published": "8000", "target": 8000}]},
            "metrics": {"ports": [{"host_ip": "::1", "published": "9090", "target": 9090}]},
        }
    }
    assert find_non_loopback_bindings(config) == []


def test_compose_ports_reject_wildcard_and_implicit_host_bindings():
    config = {
        "services": {
            "router": {"ports": [{"host_ip": "0.0.0.0", "published": "8090", "target": 8090}]},
            "api": {"ports": [{"published": "8000", "target": 8000}]},
        }
    }
    problems = find_non_loopback_bindings(config)
    assert len(problems) == 2
    assert all("explicit loopback address" in problem for problem in problems)


def test_compose_readiness_requires_healthchecks_and_healthy_dependencies():
    config = {
        "services": {
            name: {
                "healthcheck": {"test": ["CMD", "check"]},
                "environment": {
                    "NO_PROXY": "localhost,127.0.0.1,::1,router-go,guardrails,workbench-api,orchestrator",
                    "no_proxy": "localhost,127.0.0.1,::1,router-go,guardrails,workbench-api,orchestrator",
                },
            }
            for name in ("router-go", "guardrails", "workbench-api", "orchestrator")
        }
    }
    config["services"]["router-go"]["healthcheck"]["test"] = ["CMD-SHELL", "wget -Y off http://127.0.0.1:8090/healthz"]
    config["services"]["workbench-api"]["depends_on"] = {
        name: {"condition": "service_healthy"} for name in ("router-go", "guardrails")
    }
    config["services"]["orchestrator"]["depends_on"] = {
        name: {"condition": "service_healthy"}
        for name in ("router-go", "guardrails", "workbench-api")
    }
    assert find_readiness_problems(config) == []

    del config["services"]["guardrails"]["healthcheck"]
    config["services"]["orchestrator"]["depends_on"]["workbench-api"]["condition"] = "service_started"
    problems = find_readiness_problems(config)
    assert any("guardrails: readiness healthcheck is required" in problem for problem in problems)
    assert any("workbench-api must be healthy" in problem for problem in problems)


def test_compose_readiness_requires_proxy_free_internal_calls():
    config = {
        "services": {
            name: {
                "healthcheck": {"test": ["CMD", "check"]},
                "environment": {"NO_PROXY": "localhost"},
            }
            for name in ("router-go", "guardrails", "workbench-api", "orchestrator")
        }
    }
    config["services"]["router-go"]["healthcheck"]["test"] = ["CMD-SHELL", "wget http://127.0.0.1:8090/healthz"]
    problems = find_readiness_problems(config)
    assert any("router-go: loopback healthcheck must bypass inherited HTTP proxies" in problem for problem in problems)
    assert any("workbench-api: NO_PROXY must include Compose services" in problem for problem in problems)


def test_workbench_governance_bind_mount_must_be_read_only_and_match_runtime_root():
    config = {"services": {"workbench-api": {
        "image": "registry.example/aetherstack-api@sha256:" + "a" * 64,
        "environment": {"AETHERSTACK_OPERATOR_GOVERNANCE_ROOT": "/operator-governance"},
        "volumes": [{"type": "bind", "source": "/srv/aetherstack/governance",
                     "target": "/operator-governance", "read_only": True}],
    }}}
    assert find_governance_mount_problems(config) == []
    config["services"]["workbench-api"]["volumes"][0]["read_only"] = False
    assert any("must be read-only" in issue for issue in find_governance_mount_problems(config))
    config["services"]["workbench-api"]["volumes"][0]["target"] = "/wrong"
    assert any("exactly one" in issue for issue in find_governance_mount_problems(config))
