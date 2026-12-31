from src.retrieval import search_it_policy

# Check that common questions return the expected policy.

def test_docking_station_policy(client, policies):
    result = search_it_policy(
        client,
        policies,
        "Can I buy a replacement docking station myself?"
    )

    assert result["source_id"] == "IT-001"


def test_password_policy(client, policies):
    result = search_it_policy(
        client,
        policies,
        "I forgot my password. How do I reset it?"
    )

    assert result["source_id"] == "IT-002"


def test_vpn_policy(client, policies):
    result = search_it_policy(
        client,
        policies,
        "My VPN connection failed. What should I do?"
    )

    assert result["source_id"] == "IT-003"
