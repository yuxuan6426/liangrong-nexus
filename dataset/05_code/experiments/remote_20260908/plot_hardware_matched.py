"""Scientific figures from a saved matched analysis; no new estimates."""
from pathlib import Path
import argparse
import hashlib
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
RUN = ROOT / '04_experiments/runs/hardware_matched_reference_20260908_v1'


def comparison_series(data):
    pairs = ['finite_vs_ideal_tv', 'hardware_vs_ideal_tv', 'hardware_vs_local_noise_tv']
    names = ['Finite shots / ideal', 'Hardware / ideal', 'Hardware / local density']
    colors = ['#A5B4C7', '#154B72', '#DC8B43']
    if data['scope'] == 'HARDWARE_LOCAL_AND_CLOUD':
        pairs.append('cloud_noise_vs_local_noise_tv')
        names.append('Cloud noise / local density')
        colors.append('#358976')
    else:
        assert data['scope'] == 'HARDWARE_AND_LOCAL_ONLY'
    for family in ['message', 'qaoa']:
        assert all(k in data['family_results'][family]['metrics'] for k in pairs)
    return pairs, names, colors


def plot_analysis(source, output):
    data = json.loads(source.read_text())
    assert data['state'] == 'COMPLETED' and data['circuit_count'] == 1000
    pairs, names, colors = comparison_series(data)
    output.mkdir(parents=True, exist_ok=False)
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10,
        'axes.spines.top': False, 'axes.spines.right': False, 'savefig.dpi': 180})
    files = []
    def save(fig, stem):
        for extension in ['png', 'svg']:
            path = output / (stem + '.' + extension)
            fig.savefig(path, bbox_inches='tight')
            files.append(path)
        plt.close(fig)

    fig, axs = plt.subplots(1, 2, figsize=(11 if len(pairs) == 4 else 9, 4.1), sharey=True)
    for ax, family in zip(axs, ['message', 'qaoa']):
        metrics = data['family_results'][family]['metrics']
        vals = np.array([metrics[k]['mean'] for k in pairs])
        cis = np.array([metrics[k]['conditional_ci95'] for k in pairs])
        ax.bar(range(len(pairs)), vals, color=colors, width=.65)
        ax.errorbar(range(len(pairs)), vals, yerr=np.array([vals-cis[:, 0], cis[:, 1]-vals]),
                    fmt='none', color='#263644', capsize=4, lw=1.2)
        ax.set_xticks(range(len(pairs)), names, rotation=23, ha='right')
        ax.set_title(family.capitalize() + ' circuits (n = 500)')
        ax.set_ylim(0, 1)
        ax.grid(axis='y', alpha=.2)
        ax.set_axisbelow(True)
        for i, value in enumerate(vals):
            ax.text(i, value+.035, f'{value:.3f}', ha='center', fontsize=10)
    axs[0].set_ylabel('Mean total variation distance')
    fig.suptitle('Matched compiled circuits; 1,024 shots per sampled distribution', fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, .94))
    save(fig, 'matched_distances')

    fig, ax = plt.subplots(figsize=(7, 3.7))
    for family, color in zip(['message', 'qaoa'], ['#154B72', '#DC8B43']):
        rows = [r for r in data['records'] if r['family'] == family]
        ax.scatter([r['compiled_two_qubit_count'] for r in rows],
                   [r['hardware_vs_ideal_tv'] for r in rows], s=13, alpha=.35,
                   c=color, label=family.capitalize(), edgecolors='none')
    ax.set_xlabel('Compiled two-qubit gate count')
    ax.set_ylabel('Hardware / ideal total variation')
    ax.set_ylim(0, 1)
    ax.legend(frameon=False)
    ax.grid(alpha=.15)
    ax.set_title('Observed hardware discrepancy across the frozen circuit pool')
    fig.tight_layout()
    save(fig, 'gate_count_and_distance')

    if data['scope'] == 'HARDWARE_LOCAL_AND_CLOUD':
        keys = [name + '_feasible_k3' for name in ['ideal', 'finite', 'local_noise', 'cloud_noise', 'hardware']]
        metrics = data['family_results']['qaoa']['metrics']
        assert all(k in metrics for k in keys)
        vals = np.array([metrics[k]['mean'] for k in keys])
        cis = np.array([metrics[k]['conditional_ci95'] for k in keys])
        fig, ax = plt.subplots(figsize=(8, 3.9))
        ax.bar(range(5), vals, color=['#C1CDD9', '#A5B4C7', '#DC8B43', '#358976', '#154B72'], width=.65)
        ax.errorbar(range(5), vals, yerr=np.array([vals-cis[:, 0], cis[:, 1]-vals]),
                    fmt='none', color='#263644', capsize=4)
        ax.set_xticks(range(5), ['Ideal', 'Finite shots', 'Local density', 'Cloud noise', 'Hardware'])
        ax.set_ylim(0, 1.13)
        ax.set_ylabel('Probability of exactly three selected assets')
        ax.set_title('QAOA feasibility on the same 500 frozen circuits')
        ax.grid(axis='y', alpha=.2)
        ax.set_axisbelow(True)
        for i, value in enumerate(vals):
            ax.text(i, value+.035, f'{value:.3f}', ha='center')
        fig.tight_layout()
        save(fig, 'qaoa_feasible_probability')

    manifest = {'analysis_path': str(source), 'analysis_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'plot_code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'scope': data['scope'], 'plotted_distance_metrics': pairs,
        'includes_cloud_comparison': 'cloud_noise_vs_local_noise_tv' in pairs,
        'interval_scope': '95% conditional descriptive intervals across original submission blocks; one calibration snapshot only.',
        'local_noise_reference': 'Exact density matrix; no extra shot sampling layer.',
        'compiled_gate_scope': 'Unitary gates and dependency depth; terminal measurements excluded.',
        'causal_claim': False,
        'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    with (output / 'manifest.json').open('x') as handle:
        json.dump(manifest, handle, indent=2)
        handle.write(chr(10))
    print(json.dumps({'state': 'CREATED', 'files': len(files), 'source_sha256': manifest['analysis_sha256']}))
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analysis', type=Path, default=RUN/'hardware_local_comparison/analysis.json')
    parser.add_argument('--output', type=Path, default=RUN/'hardware_local_comparison/figures')
    args = parser.parse_args()
    plot_analysis(args.analysis.resolve(), args.output.resolve())
