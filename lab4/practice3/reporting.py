import numpy as np
import pandas as pd
from sklearn.metrics import normalized_mutual_info_score


def normalize_rows(matrix):
    m = np.asarray(matrix, dtype=float)
    sums = m.sum(axis=1, keepdims=True)
    sums[sums == 0] = 1.0
    return m / sums


def primary_reference(record):
    if record['kind'] == 'news':
        ref = record.get('hub')
    else:
        ref = record.get('category')
    if not ref:
        return None
    return str(ref).split(',')[0].strip() or None


def validate_against_reference(records, dominant):
    pairs = [(primary_reference(r), t) for r, t in zip(records, dominant)]
    pairs = [(ref, t) for ref, t in pairs if ref]
    if len(pairs) < 10:
        return None
    refs, topics = zip(*pairs)
    ct = pd.crosstab(pd.Series(topics, name='topic'), pd.Series(refs, name='reference'))
    purity = float(ct.max(axis=1).sum() / ct.values.sum())
    nmi = float(normalized_mutual_info_score(refs, topics))
    baseline = float(ct.sum(axis=0).max() / ct.values.sum()) 
    return {'n': len(pairs), 'purity': purity, 'baseline': baseline, 'nmi': nmi, 'crosstab': ct,
            'n_reference_labels': ct.shape[1]}


def _num(records, key):
    vals = [r.get(key) for r in records]
    return pd.to_numeric(pd.Series(vals, dtype='object'), errors='coerce')


def topic_summary(records, doc_topic, topics, labels=None, n_examples=3):
    labels = labels or {}
    W = normalize_rows(doc_topic)
    dominant = W.argmax(axis=1)
    n = len(records)
    kinds = [r['kind'] for r in records]
    kind = 'mixed' if len(set(kinds)) > 1 else (kinds[0] if kinds else 'news')
    views = _num(records, 'views')
    comments = _num(records, 'comments')
    votes = _num(records, 'votes')
    price = _num(records, 'price')
    rating = _num(records, 'rating')
    total_views = views.sum() if views.notna().any() else 0

    global_refs = [r for r in (primary_reference(x) for x in records) if r]
    global_ref_counts = pd.Series(global_refs).value_counts() if global_refs else pd.Series(dtype=int)
    global_ref_total = max(len(global_refs), 1)
    rows = []
    for k in range(W.shape[1]):
        idx = np.where(dominant == k)[0]
        order = np.argsort(-W[:, k])[:n_examples]
        row = {
            'topic': k + 1,
            'label': labels.get(str(k + 1), ''),
            'top_words': ', '.join(w['word'] for w in topics[k][:10]),
            'n_docs': int(len(idx)),
            'doc_share': len(idx) / n if n else 0.0,
            'mean_weight': float(W[:, k].mean()),
            'examples': ' | '.join(records[i]['title'] for i in order),
        }
        if kind == 'mixed':
            row['news_share'] = float(np.mean([kinds[i] == 'news' for i in idx])) if len(idx) else np.nan
        elif kind == 'news':
            if views.notna().any():
                v = views.iloc[idx]
                row['median_views'] = float(v.median()) if len(idx) else np.nan
                row['views_share'] = float(v.sum() / total_views) if total_views else np.nan
                row['attention_ratio'] = (row['views_share'] / row['doc_share']
                                          if row['doc_share'] else np.nan)
            if comments.notna().any():
                row['median_comments'] = float(comments.iloc[idx].median()) if len(idx) else np.nan
            if votes.notna().any():
                row['mean_votes'] = float(votes.iloc[idx].mean()) if len(idx) else np.nan
        else:
            if price.notna().any():
                row['median_price'] = float(price.iloc[idx].median()) if len(idx) else np.nan
            if rating.notna().any():
                row['mean_rating'] = float(rating.iloc[idx].mean()) if len(idx) else np.nan
        refs = [primary_reference(records[i]) for i in idx]
        refs = [r for r in refs if r]
        if refs:
            in_topic = pd.Series(refs).value_counts()
            best = None
            for ref, cnt in in_topic.items():
                lift = (cnt / len(refs)) / (global_ref_counts[ref] / global_ref_total)
                if cnt >= 3 and (best is None or lift > best[2]):
                    best = (ref, cnt, lift)
            if best:
                row['top_reference'] = f'{best[0]} ({best[1]} из {len(refs)}, ×{best[2]:.1f})'
        rows.append(row)
    return pd.DataFrame(rows).sort_values('n_docs', ascending=False).reset_index(drop=True)


def _fmt(value, spec='{:.1f}'):
    return '—' if value is None or (isinstance(value, float) and np.isnan(value)) else spec.format(value)


def markdown_table(df, columns, headers):
    lines = ['| ' + ' | '.join(headers) + ' |', '|' + '|'.join(['---'] * len(headers)) + '|']
    for _, r in df.iterrows():
        cells = []
        for c in columns:
            v = r.get(c, '')
            if isinstance(v, float) and np.isnan(v) and c == 'top_reference':
                v = '—'
            if c in ('doc_share', 'views_share', 'news_share'):
                cells.append(_fmt(v * 100 if pd.notna(v) else v, '{:.0f}%'))
            elif c in ('attention_ratio',):
                cells.append(_fmt(v, '{:.2f}'))
            elif c in ('median_views', 'median_comments', 'median_price', 'mean_votes', 'mean_rating'):
                cells.append(_fmt(v))
            else:
                cells.append(str(v).replace('|', '/'))
        lines.append('| ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def method_section(method, summary, validation, coherence, k, dataset, kmeans_info=None):
    kind = dataset if dataset in ('news', 'products', 'mixed') else 'news'
    out = [f'### {method.upper()} (K={k}, Coherence c_v = {coherence:.4f})\n']
    if kind == 'news':
        cols = ['topic', 'label', 'top_words', 'n_docs', 'doc_share']
        heads = ['№', 'Название темы', 'Ключевые слова', 'Статей', 'Доля']
        if 'median_views' in summary:
            cols += ['median_views', 'attention_ratio']
            heads += ['Медиана просмотров', 'Внимание/объем*']
    elif kind == 'mixed':
        cols = ['topic', 'label', 'top_words', 'n_docs', 'doc_share', 'news_share']
        heads = ['№', 'Название темы', 'Ключевые слова', 'Документов', 'Доля корпуса', 'Доля новостей в теме']
    else:
        cols = ['topic', 'label', 'top_words', 'n_docs', 'doc_share']
        heads = ['№', 'Название темы', 'Ключевые слова', 'Товаров', 'Доля']
        if 'median_price' in summary:
            cols.append('median_price'); heads.append('Медиана цены, $')
        if 'mean_rating' in summary:
            cols.append('mean_rating'); heads.append('Ср. рейтинг')
    if 'top_reference' in summary and kind != 'mixed':
        cols.append('top_reference'); heads.append('Характерный хаб/категория (×lift)')
    out.append(markdown_table(summary, cols, heads))
    if 'attention_ratio' in summary:
        out.append('\n\\* доля просмотров темы / доля ее статей: значение > 1 — тему читают чаще, чем о ней пишут.')
    out.append('\n**Типичные документы по темам:**\n')
    for _, r in summary.iterrows():
        out.append(f"- Тема {r['topic']}: {r['examples']}")
    if validation:
        name = 'хабам' if kind == 'news' else 'категориям каталога'
        out.append(f"\n**Проверка по эталону ({name}, не использовались при обучении):** "
                   f"purity = {validation['purity']:.2f} (без модели, по самой частой метке: {validation['baseline']:.2f}), NMI = {validation['nmi']:.2f} "
                   f"({validation['n']} документов, {validation['n_reference_labels']} эталонных меток).")
    if kmeans_info:
        out.append(f"\n**Кластеры (K-Means по матрице «документ — тема»):** k = {kmeans_info['k']} "
                   f"(по silhouette = {kmeans_info['silhouette']:.2f}); размеры: {kmeans_info['sizes']}.")
    return '\n'.join(out)
