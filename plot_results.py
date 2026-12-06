"""
Makes the two plots for the report from the saved CSV results.

  plots/baseline.png  core baseline: probe success and RTT for the 4 delay/loss conditions
  plots/trackb.png    Track B: best effort vs stop-and-wait (delivered fraction and elapsed time)

Each bar is the mean of the 3 runs; each dot is one run, so the spread is visible.

To run it (after the experiments): python plot_results.py
Needs matplotlib (pip install matplotlib).
"""

import csv
import os
import statistics

import matplotlib
matplotlib.use("Agg")  # draw to a file, no window
import matplotlib.pyplot as plt

BLUE, ORANGE = "#257de0", "#f47230"  # color 1 and color 2, same meaning in each plot
GRAY = "#6b6b6b"


def read_rows(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def bars_with_dots(ax, x, groups, color, width, label):
    # one bar per group (the mean) plus a dot for every single run
    means = [statistics.mean(g) for g in groups]
    ax.bar(x, means, width, color=color, label=label, zorder=2, edgecolor="white", linewidth=1.5)
    for xi, g in zip(x, groups):
        ax.scatter([xi] * len(g), g, s=22, color="white", edgecolor="black", linewidth=0.8, zorder=3)
    tops = [max(g) for g in groups]  # where I put the number, above the highest dot
    return means, tops


def tidy(ax, title, ylabel):
    ax.set_title(title, fontsize=11, loc="left")
    ax.set_ylabel(ylabel)
    ax.grid(axis="y", color="#e3e3e3", zorder=0)
    ax.spines[["top", "right"]].set_visible(False)


def plot_baseline():
    rows = read_rows("results_baseline.csv")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
    delays = [0, 50]
    w = 0.36
    for k, (loss, color) in enumerate([(0.0, BLUE), (0.05, ORANGE)]):
        x = [i + (k - 0.5) * w for i in range(len(delays))]
        succ = [[float(r["success_fraction"]) for r in rows
                 if int(r["delay_ms"]) == d and float(r["loss"]) == loss] for d in delays]
        rtt = [[float(r["mean_rtt_ms"]) for r in rows
                if int(r["delay_ms"]) == d and float(r["loss"]) == loss] for d in delays]
        m1, t1 = bars_with_dots(ax1, x, succ, color, w, f"{loss:.0%} loss")
        m2, t2 = bars_with_dots(ax2, x, rtt, color, w, f"{loss:.0%} loss")
        for xi, v, t in zip(x, m1, t1):
            ax1.text(xi, t + 0.03, f"{v:.2f}", ha="center", fontsize=8, color=GRAY)
        for xi, v, t in zip(x, m2, t2):
            ax2.text(xi, t + 3, f"{v:.1f} ms", ha="center", fontsize=8, color=GRAY)
    for ax in (ax1, ax2):
        ax.set_xticks(range(len(delays)))
        ax.set_xticklabels([f"{d} ms added delay\n(each way, A-B)" for d in delays])
    ax1.set_ylim(0, 1.15)
    ax2.set_ylim(0, 118)
    tidy(ax1, "Probes that got a matching echo", "fraction of 20 probes")
    tidy(ax2, "Round-trip time of successful probes", "mean RTT (ms)")
    fig.legend(*ax1.get_legend_handles_labels(), frameon=False, ncol=2,
               loc="upper center", bbox_to_anchor=(0.5, 0.93))
    fig.suptitle("Core baseline: 20 probes per run, 3 seeded runs per condition (dots = runs)", fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig("plots/baseline.png", dpi=160)


def plot_trackb():
    rows = read_rows("results_real.csv")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
    losses = [0.0, 0.05]
    w = 0.36
    for k, (mode, color) in enumerate([("best effort", BLUE), ("stop and wait", ORANGE)]):
        x = [i + (k - 0.5) * w for i in range(len(losses))]
        deliv = [[float(r["delivered"]) for r in rows if r["mode"] == mode and float(r["loss"]) == l] for l in losses]
        elap = [[float(r["elapsed"]) for r in rows if r["mode"] == mode and float(r["loss"]) == l] for l in losses]
        retx = [[int(r["retx"]) for r in rows if r["mode"] == mode and float(r["loss"]) == l] for l in losses]
        m1, t1 = bars_with_dots(ax1, x, deliv, color, w, mode)
        m2, t2 = bars_with_dots(ax2, x, elap, color, w, mode)
        for xi, v, t in zip(x, m1, t1):
            ax1.text(xi, t + 0.03, f"{v:.2f}", ha="center", fontsize=8, color=GRAY)
        for xi, v, t, rt in zip(x, m2, t2, retx):
            ax2.text(xi, t + 0.12, f"{v:.2f} s\nretx {statistics.mean(rt):.1f}",
                     ha="center", fontsize=8, color=GRAY)
    for ax in (ax1, ax2):
        ax.set_xticks(range(len(losses)))
        ax.set_xticklabels([f"{l:.0%} random loss\n(each way, A-B)" for l in losses])
    ax1.set_ylim(0, 1.15)
    ax2.set_ylim(0, 3.6)
    tidy(ax1, "Unique messages delivered", "fraction of 20 messages")
    tidy(ax2, "Elapsed time (sender)", "seconds")
    fig.legend(*ax1.get_legend_handles_labels(), frameon=False, ncol=2,
               loc="upper center", bbox_to_anchor=(0.5, 0.93))
    fig.suptitle("Track B: best effort vs stop-and-wait, 3 seeded runs per condition (dots = runs)", fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig("plots/trackb.png", dpi=160)


if __name__ == "__main__":
    os.makedirs("plots", exist_ok=True)
    plot_baseline()
    plot_trackb()
    print("saved plots/baseline.png and plots/trackb.png")