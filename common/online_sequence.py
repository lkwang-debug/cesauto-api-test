"""Run online checks with one initial A/B join, followed by one A departure."""

REJOIN_CASES = {'S37_002', 'S37_003', 'S37_004'}
DEPARTURE_CHECKS = {'S35_003', 'S34_002', 'S37_005', 'S38_005'}
SINGLE_JOIN_ORDER = (
    'S35_002', 'S36_002', 'S36_003',
    'S38_001', 'S38_002', 'S38_003', 'S38_004',
    'S37_001', 'S35_003', 'S34_002', 'S37_005', 'S38_005',
)


def rejoin_enabled(config):
    return config.getboolean('api_coverage', 'online_rejoin_enabled', False)


def order_once(items):
    """Keep other execution chains intact; defer this online sequence until last."""
    priority = {cid: i for i, cid in enumerate(SINGLE_JOIN_ORDER)}
    online = [item for item in items if item['case_data']['用例ID'] in priority]
    other = [item for item in items if item['case_data']['用例ID'] not in priority]
    return other + sorted(online, key=lambda item: priority[item['case_data']['用例ID']])
