import argparse
import json
import math
import os
import re
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score

import reporting

K_MIN, K_MAX = 3, 20

STOP_RU = set("""
и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне было вот от меня еще
нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него до вас нибудь опять уж вам ведь там потом
себя ничего ей может они тут где есть надо ней для мы тебя их чем была сам чтоб без будто чего раз тоже себе под
будет ж тогда кто этот того потому этого какой совсем ним здесь этом один почти мой тем чтобы нее сейчас были куда
зачем сказать всех никогда сегодня можно при наконец два об другой хоть после над больше тот через эти нас про всего
них какая много разве три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой им более всегда
конечно всю между
""".split())
STOP_EXTRA_RU = set("""
который это свой весь мочь наш ваш ваше этот тот такой самый каждый любой другой сам один первый второй
почему как-то также именно просто очень ещё еще вообще который-то
статья хабр хабра привет часть год день раз новый стать делать сделать использовать
""".split())
STOP_EN = set("""
the and for with from this that your you are not all new more can has have will its into out one two
""".split())
STOP_WORDS = STOP_RU | STOP_EXTRA_RU | STOP_EN
KEEP_POS = {'NOUN', 'ADJF', 'ADJS', 'VERB', 'INFN', 'PRTF', 'PRTS', None}  

_morph = None


def get_morph():
    global _morph
    if _morph is None:
        try:
            import pymorphy3
            _morph = pymorphy3.MorphAnalyzer()
        except ImportError:
            print('ВНИМАНИЕ: pymorphy3 не установлен — лемматизация отключена (pip install pymorphy3 pymorphy3-dicts-ru)',
                  file=sys.stderr)
            _morph = False
    return _morph


def fix_text(text):
    try:
        import ftfy
        return ftfy.fix_text(text)
    except ImportError:
        return text


def _read(path):
    if not os.path.exists(path):
        raise FileNotFoundError(f'Файл {path} не найден. Скопируйте выгрузки лабораторной 4 в {os.path.dirname(path)}/')
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def load_data(dataset, data_dir='data'):
    records = []
    if dataset in ('news', 'mixed'):
        for it in _read(os.path.join(data_dir, 'news.json')):
            records.append({
                'kind': 'news', 'title': it.get('title') or '', 'url': it.get('url'),
                'text': f"{it.get('title') or ''} {it.get('summary') or ''}",
                'hub': it.get('hub'), 'date': it.get('date'),
                'views': it.get('views'), 'comments': it.get('comments'), 'votes': it.get('votes'),
            })
    if dataset in ('products', 'mixed'):
        for it in _read(os.path.join(data_dir, 'products.json')):
            title = it.get('title') or ''
            desc = it.get('description') or ''
            if desc.strip().lower() == title.strip().lower():
                desc = ''     
            records.append({
                'kind': 'product', 'title': title, 'url': it.get('url'), 'text': f'{title} {desc}',
                'price': it.get('price'), 'rating': it.get('rating'), 'category': it.get('category'),
            })

    n0 = len(records)
    seen_urls, seen_text, unique = set(), set(), []
    for r in records:
        key = re.sub(r'\s+', ' ', r['text'].strip().lower())
        if (r['url'] and r['url'] in seen_urls) or key in seen_text:
            continue
        seen_urls.add(r['url']); seen_text.add(key)
        unique.append(r)
    print(f'Загружено {n0} документов, после дедупликации (URL и текст) осталось {len(unique)}')
    return unique


def preprocess_text(text):
    if not isinstance(text, str) or not text.strip():
        return []
    text = fix_text(text)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'[^а-яёА-ЯЁa-zA-Z]', ' ', text)
    morph = get_morph()
    lemmas = []
    for word in text.lower().split():
        if len(word) <= 2 or word in STOP_WORDS:
            continue
        if morph:
            parsed = morph.parse(word)[0]
            if parsed.tag.POS not in KEEP_POS:      
                continue
            word = parsed.normal_form
            if word in STOP_WORDS:
                continue
        lemmas.append(word)
    return lemmas


def compute_coherence(tokens, dictionary, model=None, topics=None, method='c_v'):
    from gensim.models.coherencemodel import CoherenceModel
    if model is not None:
        cm = CoherenceModel(model=model, texts=tokens, dictionary=dictionary, coherence=method)
    else:
        cm = CoherenceModel(topics=topics, texts=tokens, dictionary=dictionary, coherence=method)
    return cm.get_coherence()


def build_dictionary(tokens):
    from gensim import corpora
    dictionary = corpora.Dictionary(tokens)
    dictionary.filter_extremes(no_below=2, no_above=0.9)
    return dictionary


def run_lda(tokens, k, passes=15):
    from gensim import models
    dictionary = build_dictionary(tokens)
    corpus = [dictionary.doc2bow(t) for t in tokens]
    lda = models.LdaModel(corpus=corpus, id2word=dictionary, num_topics=k, random_state=42,
                          passes=passes, alpha='auto', eta='auto')
    coherence = compute_coherence(tokens, dictionary, model=lda)
    topics = [[{'word': w, 'weight': float(p)} for w, p in lda.show_topic(i, topn=10)] for i in range(k)]
    doc_topic = np.array([[p for _, p in sorted(lda.get_document_topics(bow, minimum_probability=0))]
                          for bow in corpus])
    return {'model': lda, 'coherence': coherence, 'topics': topics, 'doc_topic': doc_topic,
            'corpus': corpus, 'dictionary': dictionary}


def run_nmf(tokens, k):
    strings = [' '.join(t) for t in tokens]
    vec = TfidfVectorizer(max_features=1000, min_df=2, max_df=0.9)
    tfidf = vec.fit_transform(strings)
    nmf = NMF(n_components=k, random_state=42, max_iter=500, init='nndsvda')
    W = nmf.fit_transform(tfidf)
    names = vec.get_feature_names_out()
    topics, words_only = [], []
    for topic in nmf.components_:
        ind = topic.argsort()[:-11:-1]
        topics.append([{'word': names[i], 'weight': float(topic[i])} for i in ind])
        words_only.append([names[i] for i in ind])
    from gensim import corpora
    coherence = compute_coherence(tokens, corpora.Dictionary(tokens), topics=words_only)
    return {'model': nmf, 'coherence': coherence, 'topics': topics, 'doc_topic': W}


def select_k(method, tokens, k_range):
    scores = {}
    for k in k_range:
        if method == 'lda':
            res = run_lda(tokens, k, passes=5)
        else:
            res = run_nmf(tokens, k)
        scores[k] = float(res['coherence'])
        print(f'  {method.upper()} K={k:>2}: coherence={scores[k]:.4f}')
    return scores


def plot_top_words(topics, title, path, n_top_words=10, ncols=5):
    k = len(topics)
    nrows = math.ceil(k / ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(5 * ncols, 4 * nrows), sharex=False)
    axes = np.atleast_1d(axes).flatten()
    for i, ax in enumerate(axes):
        if i >= k:
            ax.axis('off')
            continue
        words = [t['word'] for t in topics[i][:n_top_words]]
        weights = [t['weight'] for t in topics[i][:n_top_words]]
        ax.barh(words, weights, height=0.7)
        ax.set_title(f'Топик {i + 1}', fontsize=16)
        ax.invert_yaxis()
        ax.tick_params(axis='both', labelsize=11)
    plt.suptitle(title, fontsize=20)
    plt.tight_layout(rect=(0, 0, 1, 0.96))
    plt.savefig(path, dpi=110)
    plt.close()
    print(f'Топ-слова: {path}')


def plot_wordclouds(topics, title, path, ncols=5):
    try:
        from wordcloud import WordCloud
    except ImportError:
        print('wordcloud не установлен — облака слов пропущены', file=sys.stderr)
        return
    k = len(topics)
    nrows = math.ceil(k / ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(4.5 * ncols, 3 * nrows))
    axes = np.atleast_1d(axes).flatten()
    for i, ax in enumerate(axes):
        ax.axis('off')
        if i < k:
            freq = {t['word']: max(t['weight'], 1e-9) for t in topics[i]}
            wc = WordCloud(width=600, height=360, background_color='white').generate_from_frequencies(freq)
            ax.imshow(wc, interpolation='bilinear')
            ax.set_title(f'Топик {i + 1}', fontsize=14)
    plt.suptitle(title, fontsize=18)
    plt.tight_layout(rect=(0, 0, 1, 0.95))
    plt.savefig(path, dpi=100)
    plt.close()
    print(f'Облака слов: {path}')


def plot_coherence(curves, path):
    plt.figure(figsize=(10, 5))
    colors = {'lda': 'tab:blue', 'nmf': 'tab:orange'}
    for method, scores in curves.items():
        ks, vals = list(scores), list(scores.values())
        best = ks[int(np.argmax(vals))]
        plt.plot(ks, vals, marker='o', color=colors.get(method), label=f'{method.upper()} (оптимум K={best})')
        plt.axvline(best, color=colors.get(method), linestyle='--', alpha=0.5)
    plt.title('Выбор числа тем по Coherence (c_v)')
    plt.xlabel('Число тем K'); plt.ylabel('Coherence c_v'); plt.grid(True); plt.legend()
    plt.tight_layout(); plt.savefig(path, dpi=110); plt.close()
    print(f'График coherence: {path}')


def cluster_documents(W, k='auto'):
    X = reporting.normalize_rows(W)
    if k == 'auto':
        best = None
        for kk in range(2, min(8, len(X) - 1) + 1):
            labels = KMeans(n_clusters=kk, random_state=42, n_init=10).fit_predict(X)
            if len(set(labels)) < 2:
                continue
            s = silhouette_score(X, labels)
            if best is None or s > best[1]:
                best = (kk, s, labels)
        kk, s, labels = best
    else:
        kk = int(k)
        labels = KMeans(n_clusters=kk, random_state=42, n_init=10).fit_predict(X)
        s = silhouette_score(X, labels) if len(set(labels)) > 1 else float('nan')
    sizes = {int(c): int(n) for c, n in pd.Series(labels).value_counts().sort_index().items()}
    return labels, {'k': kk, 'silhouette': float(s), 'sizes': sizes}


def save_method_outputs(prefix, method, res, records, k, labels_map, clusters_arg, dataset):
    W = reporting.normalize_rows(res['doc_topic'])
    dominant = W.argmax(axis=1)
    cl_labels, cl_info = cluster_documents(W, clusters_arg)

    topics_json = [{'topic': i + 1, 'label': labels_map.get(str(i + 1), ''), 'words': t}
                   for i, t in enumerate(res['topics'])]
    with open(f'{prefix}_{method}_topics.json', 'w', encoding='utf-8') as f:
        json.dump(topics_json, f, ensure_ascii=False, indent=2)

    df = pd.DataFrame({'doc_id': range(len(records)), 'kind': [r['kind'] for r in records],
                       'title': [r['title'] for r in records], 'url': [r['url'] for r in records],
                       'dominant_topic': dominant + 1, 'dominant_weight': W.max(axis=1).round(4)})
    for i in range(W.shape[1]):
        df[f'topic_{i + 1}'] = W[:, i].round(4)
    df['cluster'] = cl_labels
    df.to_csv(f'{prefix}_{method}_doc_topic.csv', index=False, encoding='utf-8')

    summary = reporting.topic_summary(records, W, res['topics'], labels_map)
    summary.to_csv(f'{prefix}_{method}_summary.csv', index=False, encoding='utf-8')

    plot_top_words(res['topics'], f'{method.upper()}: топ-слова тем (K={k})', f'{prefix}_{method}_top_words.png')
    plot_wordclouds(res['topics'], f'{method.upper()}: облака слов (K={k})', f'{prefix}_{method}_wordcloud.png')

    if method == 'lda':
        try:
            import pyLDAvis
            import pyLDAvis.gensim_models as gensimvis
            vis = gensimvis.prepare(res['model'], res['corpus'], res['dictionary'])
            pyLDAvis.save_html(vis, f'{prefix}_lda_vis.html')
            print(f'pyLDAvis: {prefix}_lda_vis.html')
        except Exception as e:             
            print(f'pyLDAvis не создан: {e}', file=sys.stderr)

    validation = None if dataset == 'mixed' else reporting.validate_against_reference(records, dominant)
    return reporting.method_section(method, summary, validation, res['coherence'], k, dataset, cl_info), summary


TASKS = {
    'news': ('Выявить, о чём пишут в потоке IT-публикаций Хабра и какие темы читают активнее всего '
             '(просмотры, комментарии, рейтинг — если собраны пауком).'),
    'products': ('Автоматически сгруппировать ассортимент интернет-магазина спортивной одежды по названиям и описаниям '
                 'и сверить найденные темы с реальными категориями каталога.'),
    'mixed': ('Контрольный эксперимент: что происходит, если обучить одну модель на двух разнородных корпусах '
              '(новости + товары). Практического смысла у объединения нет — см. README.'),
}


def main():
    ap = argparse.ArgumentParser(description='Тематическое моделирование (LDA / NMF)')
    ap.add_argument('--dataset', required=True, choices=['news', 'products', 'mixed'])
    ap.add_argument('--method', choices=['lda', 'nmf', 'both'])
    ap.add_argument('--compare', action='store_true', help='сравнить LDA и NMF (включает --method both)')
    ap.add_argument('--topics', default='10', help="число тем K или 'auto' (перебор 3..20 по coherence)")
    ap.add_argument('--clusters', default='auto', help="число кластеров K-Means или 'auto' (silhouette 2..8)")
    ap.add_argument('--labels', help='JSON с названиями тем: {"lda": {"1": "..."}, "nmf": {"1": "..."}}')
    ap.add_argument('--data-dir', default='data', help='папка с news.json и products.json (выгрузки лабораторной 4)')
    ap.add_argument('--output', required=True, help='префикс файлов результата, напр. results/news')
    args = ap.parse_args()

    if args.compare:
        args.method = 'both'
    if not args.method:
        ap.error('Укажите --method или --compare')
    methods = ['lda', 'nmf'] if args.method == 'both' else [args.method]
    os.makedirs(os.path.dirname(args.output) or '.', exist_ok=True)

    labels_all = {}
    if args.labels:
        with open(args.labels, encoding='utf-8') as f:
            labels_all = json.load(f)

    records = load_data(args.dataset, args.data_dir)
    print('Предобработка (очистка, лемматизация, стоп-слова)...')
    tokens_all = [preprocess_text(r['text']) for r in records]
    keep = [i for i, t in enumerate(tokens_all) if len(t) >= 2]
    records = [records[i] for i in keep]
    tokens = [tokens_all[i] for i in keep]
    if len(tokens) < 10:
        sys.exit('ОШИБКА: слишком мало валидных документов.')
    print(f'Осталось {len(tokens)} документов (>= 2 значимых слов), '
          f'средняя длина {np.mean([len(t) for t in tokens]):.1f} лемм')

    ks, curves = {}, {}
    if args.topics == 'auto':
        k_max = min(K_MAX, max(K_MIN, len(tokens) // 5))
        for m in methods:
            print(f'Подбор K для {m.upper()} ({K_MIN}..{k_max})...')
            curves[m] = select_k(m, tokens, range(K_MIN, k_max + 1))
            ks[m] = max(curves[m], key=curves[m].get)
            print(f'  -> лучшее K для {m.upper()}: {ks[m]}')
        plot_coherence(curves, f'{args.output}_coherence.png')
        with open(f'{args.output}_coherence.json', 'w', encoding='utf-8') as f:
            json.dump({m: {str(k): v for k, v in c.items()} for m, c in curves.items()}, f, indent=2)
    else:
        ks = {m: int(args.topics) for m in methods}

    sections, results, topic_words = [], {}, {}
    for m in methods:
        print(f'\nОбучение {m.upper()} (K={ks[m]})...')
        res = run_lda(tokens, ks[m]) if m == 'lda' else run_nmf(tokens, ks[m])
        print(f'{m.upper()} Coherence: {res["coherence"]:.4f}')
        section, summary = save_method_outputs(args.output, m, res, records, ks[m],
                                               labels_all.get(m, {}), args.clusters, args.dataset)
        sections.append(section)
        results[m] = (res['coherence'], ks[m])
        topic_words[m] = res['topics']

    template_path = f'{args.output}_labels_template.json'
    if not os.path.exists(template_path):
        with open(template_path, 'w', encoding='utf-8') as f:
            json.dump({'_подсказка': 'впишите название каждой темы по ключевым словам и запустите с --labels',
                       **{m: {str(i + 1): '' for i in range(ks[m])} for m in methods},
                       '_ключевые_слова': {m: {str(i + 1): ', '.join(w['word'] for w in t[:5])
                                               for i, t in enumerate(topic_words[m])} for m in methods}},
                      f, ensure_ascii=False, indent=2)

    lines = [f'# Результаты тематического моделирования: {args.dataset}\n',
             f'**Задача:** {TASKS[args.dataset]}\n',
             f'**Корпус:** {len(tokens)} документов после очистки, дедупликации и лемматизации.\n']
    if len(results) == 2:
        (lc, lk), (nc, nk) = results['lda'], results['nmf']
        win = 'LDA' if lc > nc else 'NMF'
        lines.append(f'## Сравнение методов\n\n| Метод | K | Coherence c_v |\n|---|---|---|\n'
                     f'| LDA | {lk} | {lc:.4f} |\n| NMF | {nk} | {nc:.4f} |\n\n'
                     f'Выше coherence у **{win}** (разница {abs(lc - nc):.4f}). Coherence — не единственный критерий: '
                     f'темы оценивались и по интерпретируемости (см. таблицы ниже).\n')
    lines.append('## Темы и их интерпретация\n')
    lines.extend(s + '\n' for s in sections)
    with open(f'{args.output}_report.md', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print(f'\nОтчёт: {args.output}_report.md\nГотово.')


if __name__ == '__main__':
    main()
