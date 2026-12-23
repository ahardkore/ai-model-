"""Installer readiness check for the bundled OCR models and Chromium runtime.

Called after pip and Playwright installation. Failures abort installer completion;
no user settings, accounts, or internet-enabled flags are changed.
"""


def main():
    import os
    from pathlib import Path
    bundled=Path(__file__).resolve().parent.parent/'browsers'
    if bundled.is_dir():os.environ['PLAYWRIGHT_BROWSERS_PATH']=str(bundled)
    from rapidocr import RapidOCR
    from playwright.sync_api import sync_playwright
    # Loads packaged CPU models now so a broken OCR install fails during setup.
    RapidOCR(params={'EngineConfig.onnxruntime.intra_op_num_threads':1,
                     'EngineConfig.onnxruntime.inter_op_num_threads':1,
                     'Global.log_level':'error'})
    with sync_playwright() as driver:
        browser=driver.chromium.launch(headless=True,chromium_sandbox=True)
        try:
            page=browser.new_page()
            page.set_content('<p>Grove browser ready</p>')
            if page.locator('p').inner_text()!='Grove browser ready':
                raise RuntimeError('Chromium readiness assertion failed')
        finally:browser.close()
    print('Grove OCR models and Chromium are ready.')


if __name__=='__main__':main()
