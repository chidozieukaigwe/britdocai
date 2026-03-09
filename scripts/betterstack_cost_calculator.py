#!/usr/bin/env python3
"""Estimate monthly metric ingestion size for BetterStack.

Usage: python3 scripts/betterstack_cost_calculator.py --series 200 --interval 15

Outputs approximate GB/month of metric samples given series count and scrape interval.
"""
import argparse


def estimate_gb_month(series_count: int, interval_seconds: int, bytes_per_sample: int = 100) -> float:
    scrapes_per_day = 86400 / interval_seconds
    samples_per_day = series_count * scrapes_per_day
    bytes_per_day = samples_per_day * bytes_per_sample
    gb_month = bytes_per_day * 30 / (1024 ** 3)
    return gb_month


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--series", type=int, required=True, help="Estimated unique metric series")
    p.add_argument("--interval", type=int, default=15, help="Scrape interval in seconds")
    p.add_argument("--bytes", type=int, default=100, help="Approx bytes per sample")
    args = p.parse_args()

    gb = estimate_gb_month(args.series, args.interval, args.bytes)
    print(f"Estimated ingestion: {gb:.2f} GB/month (series={args.series}, interval={args.interval}s, bytes/sample={args.bytes})")


if __name__ == "__main__":
    main()
