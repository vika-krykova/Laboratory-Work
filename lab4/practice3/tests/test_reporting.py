import numpy as np
import pytest

import reporting

TOPICS = [[{'word': 'ии', 'weight': 1.0}], [{'word': 'php', 'weight': 1.0}]]


def make_records(n=20):
    recs = []
    for i in range(n):
        ai = i < n // 2
        recs.append({'kind': 'news', 'title': f'doc{i}', 'url': f'u{i}',
                     'hub': 'Искусственный интеллект' if ai else 'Информационная безопасность',
                     'views': 1000 if ai else 3000, 'comments': 1, 'votes': 5})
    return recs


def test_normalize_rows_sums_to_one():
    m = reporting.normalize_rows(np.array([[2, 2], [0, 0], [1, 3]]))
    assert np.allclose(m.sum(axis=1)[[0, 2]], 1)


def test_topic_summary_counts_shares_and_attention():
    recs = make_records()
    W = np.array([[1, 0]] * 10 + [[0, 1]] * 10)
    s = reporting.topic_summary(recs, W, TOPICS)
    assert s['n_docs'].sum() == 20 and set(s['doc_share']) == {0.5}
    sec = s[s['top_words'] == 'php'].iloc[0]
    assert sec['attention_ratio'] == pytest.approx(1.5)
    assert 'Информационная безопасность' in sec['top_reference']


def test_validation_perfect_topics_give_purity_one():
    recs = make_records()
    dominant = np.array([0] * 10 + [1] * 10)
    v = reporting.validate_against_reference(recs, dominant)
    assert v['purity'] == 1.0 and v['nmi'] == pytest.approx(1.0) and v['baseline'] == 0.5


def test_validation_skipped_without_reference():
    recs = [{'kind': 'product', 'title': 't', 'url': 'u', 'category': None}] * 12
    assert reporting.validate_against_reference(recs, np.zeros(12, dtype=int)) is None


def test_mixed_reports_news_share():
    recs = make_records(10) + [{'kind': 'product', 'title': 'p', 'url': 'p', 'price': 5}] * 10
    W = np.array([[1, 0]] * 10 + [[0, 1]] * 10)
    s = reporting.topic_summary(recs, W, TOPICS)
    assert sorted(s['news_share']) == [0.0, 1.0]
