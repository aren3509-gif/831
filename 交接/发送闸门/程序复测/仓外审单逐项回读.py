"""Scoped test fixture for the rule-change and resealing tests."""
def read_test_verdict(gate, side, payload, original, packet, report):
    evidence = gate.evidence
    ref = payload['review']
    case = payload['case']
    assert ref['packetSHA256'] == evidence.digest(packet)
    assert ref['reportSHA256'] == evidence.digest(report)
    assert case['body'] == packet['正文'] and payload['caseSHA256'] == evidence.digest(case)
    expected = {'问题:' + key: val for key, val in report['逐项'].items()}
    expected.update({'检查点:' + key: val for key, val in report['逐处'].items()})
    if '本条核查' in report:
        expected['本条核查'] = report['本条核查']
    units = case['units']
    assert len(expected) == len(units) and set(expected) == {u['id'] for u in units}
    identity = dict(side=side, policy=payload['policy'], reviewId=ref['reviewId'],
                    originalRunId=original['runId'], originalReviewer=original['reviewerPrincipal'],
                    originalChallengeId=original['challengeId'], packetSHA256=ref['packetSHA256'],
                    reportSHA256=ref['reportSHA256'], caseSHA256=payload['caseSHA256'])
    checks = []
    for unit in units:
        matches = unit['answer'] == expected[unit['id']]
        checks.append(dict(id=unit['id'], status='supported' if matches else 'unsupported',
                           reason='仓外规则变更试具逐项比对预登记的测试答卷'))
    return dict(identity=identity, semanticRunId=original['runId'], semanticPrincipal=original['reviewerPrincipal'],
                semanticOrigin='original-platform', checks=checks)
