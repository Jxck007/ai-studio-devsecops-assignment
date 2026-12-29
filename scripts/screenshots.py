"""Capture monitoring screenshots for the evidence folder.
Runs inside the Playwright container on the compose monitoring network:
  docker run --rm --network container:studio-grafana-1 -e GRAFANA_ADMIN_PASSWORD=... -v $PWD:/work \
    <playwright image> python /work/scripts/screenshots.py <outdir> <prefix> grafana
  docker run --rm --network studio_monitoring -v $PWD:/work <playwright image> \
    python /work/scripts/screenshots.py <outdir> <prefix> alerts
"""
import base64
import os
import sys

from playwright.sync_api import sync_playwright

out, prefix = sys.argv[1], sys.argv[2]
mode = sys.argv[3] if len(sys.argv) > 3 else "all"
# Grafana's default root_url is http://localhost:3000, so the grafana shot runs with
# --network container:<grafana> and reaches it on localhost.
os.makedirs(out, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch()
    basic = base64.b64encode(f"admin:{os.environ.get('GRAFANA_ADMIN_PASSWORD', '')}".encode()).decode()
    ctx = browser.new_context(viewport={"width": 1600, "height": 1250}, locale="en-US", timezone_id="Asia/Kolkata",
                              extra_http_headers={"Authorization": f"Basic {basic}"})
    page = ctx.new_page()
    if mode == "grafana":
        page.goto("http://localhost:3000/d/studio-overview/ai-studio-production-overview?orgId=1&from=now-45m&to=now")
        page.wait_for_timeout(20000)
        page.screenshot(path=f"{out}/{prefix}-grafana-dashboard.png")
    if mode == "grafana":
        browser.close()
        sys.exit(0)
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, locale="en-US")
    page = ctx.new_page()

    page.goto("http://prometheus:9090/alerts")
    page.wait_for_timeout(3000)
    for label in ("SyntheticUserJourneyFailing",):
        loc = page.get_by_text(label, exact=False).first
        if loc.count():
            loc.click()
    page.wait_for_timeout(1000)
    page.screenshot(path=f"{out}/{prefix}-prometheus-alerts.png", full_page=True)

    page.goto("http://alertmanager:9093/#/alerts")
    page.wait_for_timeout(3000)
    page.screenshot(path=f"{out}/{prefix}-alertmanager.png", full_page=True)
    browser.close()
print("screenshots written to", out)
