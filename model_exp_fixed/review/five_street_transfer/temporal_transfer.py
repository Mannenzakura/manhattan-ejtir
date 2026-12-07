"""Test the frozen street-median delay estimator across each of the five streets."""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median


TRAIN = {'2024-10-02', '2024-10-16'}
TEST = {'2024-11-06', '2024-11-13'}


def evaluate(bundle, output):
    source = bundle / 'evidence/speed_universe/eligible_link_days.csv'
    with source.open(encoding='utf-8-sig', newline='') as infile:
        rows = list(csv.DictReader(infile))
    if len({(r['day'], r['link_id']) for r in rows}) != len(rows):
        raise ValueError('Expected one observation per link and local date')
    names = {}
    for row in rows:
        street = row['street'].split(' - ', 1)[0].removesuffix(' Street').removesuffix(' St')
        if row['link_id'] in names and names[row['link_id']] != street:
            raise ValueError('Street identity changes for this directed link')
        names[row['link_id']] = street
        row['street_name'] = street
        row['residual_s'] = float(row['observed_window_median_time_mean_s']) - float(row['modeled_am_time_s'])
    street_names = sorted(set(names.values()))
    if set(street_names) != {'23rd','34th','42nd','49th','57th'}:
        raise ValueError(f'Unexpected street coverage: {street_names!r}')

    comparisons = []
    scores = []
    for held_out in street_names:
        train = [r for r in rows if r['day'] in TRAIN and r['street_name'] != held_out]
        test = [r for r in rows if r['day'] in TEST and r['street_name'] == held_out]
        if {r['day'] for r in test} != TEST or {r['day'] for r in train} != TRAIN:
            raise ValueError(f'Missing temporal support for {held_out}')
        if {r['link_id'] for r in train} & {r['link_id'] for r in test}:
            raise ValueError('Training and test links overlap')
        by_link = defaultdict(list)
        for r in train:
            by_link[r['link_id']].append(r['residual_s'])
        by_street = defaultdict(list)
        for link, residuals in by_link.items():
            by_street[names[link]].append(median(residuals))
        if len(by_street) != len(street_names)-1:
            raise ValueError(f'Training streets missing in fold {held_out}')
        allowance = max(0.0, median(median(group) for group in by_street.values()))
        for day in sorted(TEST):
            group = [r for r in test if r['day'] == day]
            for r in group:
                comparisons.append(dict(street=held_out, date=day, link=r['link_id'],
                    baseline_time_s=float(r['modeled_am_time_s']), observed_time_s=float(r['observed_window_median_time_mean_s']),
                    predicted_time_s=float(r['modeled_am_time_s'])+allowance))
            scores.append(dict(street=held_out, date=day, n_links=len(group), train_links=len(by_link), allowance_s=allowance,
                baseline_mae_s=mean(abs(r['residual_s']) for r in group),
                corrected_mae_s=mean(abs(r['residual_s']-allowance) for r in group)))
    output.mkdir(exist_ok=True,parents=True)
    for name, values in [('street_date',scores),('link_day',comparisons)]:
        with (output/f'{name}.csv').open('w',encoding='utf8',newline='') as f:
            w = csv.DictWriter(f,fieldnames=values[0]); w.writeheader(); w.writerows(values)
    report = dict(input_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        method='Equal weight to each of five held-out streets and two later dates. Each fold fits four different streets, using October 2 and 16 only. October 9 is unused.',
        scope='Retrospective spatial and temporal transfer diagnostic for tagged-vehicle block times; no change to equilibrium route costs or official validation observations.',
        held_out_streets=len(street_names), test_days=sorted(TEST), groups=len(scores), link_days=len(comparisons),
        unique_test_links=len({r['link'] for r in comparisons}), minimum_group_size=min(r['n_links'] for r in scores),
        mae_base_s=mean(r['baseline_mae_s'] for r in scores), mae_corrected_s=mean(r['corrected_mae_s'] for r in scores),
        improved_groups=sum(r['corrected_mae_s']<r['baseline_mae_s'] for r in scores),
        improved_links_days=sum(abs(r['predicted_time_s']-r['observed_time_s'])<abs(r['baseline_time_s']-r['observed_time_s']) for r in comparisons),
        per_street={s:{k:mean(r[k] for r in scores if r['street']==s) for k in ('allowance_s','baseline_mae_s','corrected_mae_s')} for s in street_names})
    (output/'summary.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    options=p.parse_args()
    evaluate(options.bundle,options.output)
