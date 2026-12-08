SCOPE = 'G2 frozen 2026-12-07 (plan §6.1.1)'


def annotate(data, deferred):
    return {**data, 'scope': SCOPE, 'deferred': deferred}
