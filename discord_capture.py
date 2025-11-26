import os
import time
import argparse
import json
import logging
from datetime import datetime
from playwright.sync_api import sync_playwright

class DiscordCapturer:
    def __init__(self, config_path="config.json", log_file=None):
        self.config = self._load_config(config_path)
        self.logger = self._setup_logger(log_file)
        self.browser = None
        self.context = None
        self.page = None
        self.metadata = {}
        self.messages_data = {}
        
    def _setup_logger(self, log_file):
        logger = logging.getLogger("DiscordCapturer")
        logger.setLevel(logging.INFO)
        formatter = logging.Formatter('[%(asctime)s] %(levelname)s: %(message)s', datefmt='%Y-%m-%d %H:%M:%S')

        # Console Handler
        ch = logging.StreamHandler()
        ch.setFormatter(formatter)
        logger.addHandler(ch)

        # File Handler
        if not log_file:
            # Default log file if not specified
            log_dir = "logs"
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, f"capture_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
        
        fh = logging.FileHandler(log_file, encoding='utf-8')
        fh.setFormatter(formatter)
        logger.addHandler(fh)
        
        return logger

    def _load_config(self, path):
        if not os.path.exists(path):
            raise FileNotFoundError(f"Config file not found: {path}")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _load_metadata(self):
        meta_file = self.config["paths"]["meta_file"]
        if os.path.exists(meta_file):
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                return {}
        return {}

    def _save_metadata(self, data):
        meta_file = self.config["paths"]["meta_file"]
        try:
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
        except Exception as e:
            self.logger.warning(f"Failed to save metadata: {e}")

    def handle_error(self, error_msg):
        """Save log and screenshot/MHTML on error"""
        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            log_dir = os.path.join(os.getcwd(), self.config["paths"]["error_log_dir"], timestamp)
            os.makedirs(log_dir, exist_ok=True)
            
            self.logger.error(f"Error occurred! Saving logs to: {log_dir}")
            
            with open(os.path.join(log_dir, "error.txt"), "w", encoding="utf-8") as f:
                f.write(str(error_msg))
                
            if self.page:
                try:
                    self.page.screenshot(path=os.path.join(log_dir, "error_screenshot.png"), full_page=False, timeout=5000)
                    self.save_page_mhtml(os.path.join(log_dir, "error_context.mhtml"))
                except Exception as e:
                    self.logger.error(f"Failed to capture error screenshot/MHTML: {e}")
        except Exception as e:
            self.logger.error(f"Additional error during error handling: {e}")

    def save_page_mhtml(self, filepath):
        """Save full page (including CSS/JS) as MHTML"""
        try:
            client = self.page.context.new_cdp_session(self.page)
            data = client.send("Page.captureSnapshot", {"format": "mhtml"})
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(data['data'])
            self.logger.info(f"Full page saved (MHTML): {filepath}")
        except Exception as e:
            self.logger.warning(f"MHTML save failed: {e}")
            try:
                with open(filepath.replace(".mhtml", ".html"), "w", encoding="utf-8") as f:
                    f.write(self.page.content())
                self.logger.info(f"Fallback: Saved as standard HTML.")
            except:
                pass

    def save_page_html(self, filepath):
        """Save page source as HTML"""
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(self.page.content())
            self.logger.info(f"Page source saved (HTML): {filepath}")
        except Exception as e:
            self.logger.warning(f"HTML save failed: {e}")

    def setup_browser(self, headless=True):
        self.logger.info("Starting browser...")
        p = sync_playwright().start()
        self.browser = p
        
        user_data_dir = os.path.join(os.getcwd(), self.config["paths"]["session_dir"])
        os.makedirs(user_data_dir, exist_ok=True)
        
        browser_cfg = self.config["browser"]
        self.context = p.chromium.launch_persistent_context(
            user_data_dir,
            headless=headless,
            viewport=browser_cfg["viewport"],
            args=browser_cfg["args"],
            user_agent=browser_cfg.get("user_agent")
        )
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        
        # Register script initialization
        self.inject_scripts()

    def _load_scripts(self):
        script_path = self.config["paths"]["scripts_file"]
        if os.path.exists(script_path):
            with open(script_path, "r", encoding="utf-8") as f:
                return f.read()
        return ""

    def inject_scripts(self):
        js_content = self._load_scripts()
        if js_content:
            # Use add_init_script to bypass CSP (injects automatically on every page load)
            self.context.add_init_script(script=js_content)
            self.logger.info("External scripts (scripts.js) registered for initialization.")

    def navigate_and_wait_login(self, url):
        self.logger.info(f"Navigating to: {url}")
        self.page.goto(url)
        time.sleep(self.config["timeouts"]["page_load"])
        
        if "/channels/" not in self.page.url:
            self.logger.warning("\n" + "="*50)
            self.logger.warning(" [!] Not on a channel page. (Login might be required)")
            self.logger.warning(" [!] Please log in via the browser window and navigate to the channel.")
            self.logger.warning(" [!] Waiting for channel page (URL containing '/channels/')...")
            self.logger.warning("="*50 + "\n")
            
            try:
                self.page.wait_for_url("**/channels/**", timeout=0)
                self.logger.info("Login and channel entry detected!")
            except Exception as e:
                self.logger.error(f"Error while waiting: {e}")
                raise e

        self.logger.info(f"Waiting for stabilization and loading ({self.config['timeouts']['stabilize']}s)...")
        time.sleep(self.config["timeouts"]["stabilize"])

    def find_scroller(self):
        self.logger.info("Searching for chat list and identifying scroller...")
        chat_list_sel = self.config["selectors"]["chat_list"]
        
        try:
            chat_list = self.page.locator(chat_list_sel)
            chat_list.wait_for(state="attached", timeout=self.config["timeouts"]["element_wait"])
            chat_list.click()
            
            # Call external script function
            scroller_found = self.page.evaluate(f"window.DiscordCapture.findScroller('{chat_list_sel}')")
            
            if not scroller_found:
                self.logger.warning("Scroller element not found.")
                return None
                
            return self.page.locator(f'[{self.config["selectors"]["scroller_attr"]}="true"]')
            
        except Exception as e:
            self.logger.error(f"Failed to find scroller: {e}")
            return None

    def load_history(self, scroller, last_captured_id):
        self.logger.info("Phase 1: Loading past messages (Smart Mode)...")
        
        no_change_count = 0
        max_no_change = self.config["scroll"]["max_no_change"]
        reached_last_capture = False
        
        while True:
            prev_height = scroller.evaluate("node => node.scrollHeight")
            prev_top_msg_id = self.get_top_message_id()
            
            # Check for duplicates
            if last_captured_id and self.is_message_visible(last_captured_id):
                self.logger.info(f"Found previous capture point ({last_captured_id})! Stopping load.")
                reached_last_capture = True
                break

            # Trigger loading
            scroller.evaluate("node => node.scrollTop = 0")
            
            # Detect changes
            loaded = False
            for _ in range(10):
                time.sleep(self.config["scroll"]["history_poll_interval"])
                curr_height = scroller.evaluate("node => node.scrollHeight")
                curr_top_msg_id = self.get_top_message_id()
                
                if curr_height > prev_height or curr_top_msg_id != prev_top_msg_id:
                    self.logger.info(f"Load success! (Height: {prev_height} -> {curr_height})")
                    loaded = True
                    no_change_count = 0
                    break
            
            if loaded: continue
            
            # Handle stagnation
            no_change_count += 1
            self.logger.info(f"Loading stalled... ({no_change_count}/{max_no_change})")
            
            self.trigger_loading_action(scroller)
            
            if no_change_count >= 3:
                time.sleep(10)
            else:
                time.sleep(2)
            
            if no_change_count >= max_no_change:
                self.logger.info("Cannot load more history (Reached top).")
                break
        
        # Adjust position
        if reached_last_capture and last_captured_id:
            self.logger.info("Scrolling to previous capture point...")
            self.scroll_to_message(last_captured_id)
        else:
            scroller.evaluate("node => node.scrollTop = 0")
        
        time.sleep(self.config["timeouts"]["scroll_wait"])

    def capture_loop(self, scroller, output_base, start_index, last_captured_id):
        self.logger.info("Phase 2: Starting capture and data extraction...")
        
        page_index = start_index
        last_scroll_top = -1
        stuck_attempts = 0
        new_last_id = last_captured_id
        
        filename_base, ext = os.path.splitext(output_base)
        viewport_height = self.page.viewport_size['height']
        
        while True:
            # Check status
            current_scroll_top = int(scroller.evaluate("node => node.scrollTop"))
            scroll_height = int(scroller.evaluate("node => node.scrollHeight"))
            client_height = int(scroller.evaluate("node => node.clientHeight"))
            max_scroll_top = scroll_height - client_height
            
            current_filename = f"{filename_base}_{page_index:03d}{ext}"
            self.logger.info(f"Capturing: {current_filename} (Pos: {current_scroll_top}/{max_scroll_top})")
            
            # Extract text
            self.extract_messages(new_last_id)
            # Update latest ID
            if self.messages_data:
                sorted_ids = sorted(self.messages_data.keys(), key=lambda x: int(x.split('-')[-1]) if '-' in x else 0)
                if sorted_ids:
                    new_last_id = sorted_ids[-1]

            # Screenshot
            try:
                self.page.screenshot(
                    path=current_filename, 
                    full_page=False, 
                    timeout=self.config["timeouts"]["screenshot"], 
                    animations="disabled"
                )
            except Exception as e:
                self.logger.error(f"Capture failed: {e}")
                self.handle_error(f"Screenshot Failed: {e}")

            # Save HTML
            self.save_page_html(f"{filename_base}_{page_index:03d}.html")

            # Termination condition
            if current_scroll_top >= (max_scroll_top - 5):
                self.logger.info("Reached end of scroll.")
                break
            
            # Stagnation check
            if current_scroll_top == last_scroll_top and page_index > 1:
                stuck_attempts += 1
                if stuck_attempts >= self.config["scroll"]["max_stuck_attempts"]:
                    self.logger.info("Stopping due to scroll stuck.")
                    break
                time.sleep(5)
            else:
                stuck_attempts = 0
            
            last_scroll_top = current_scroll_top
            
            # Move to next page (Smart Scroll)
            next_top = self.calculate_next_scroll_top()
            if next_top and next_top > (current_scroll_top + 10):
                scroller.evaluate(f"node => node.scrollTop = {next_top}")
            else:
                scroll_amount = viewport_height - self.config["scroll"]["overlap"]
                scroller.evaluate(f"node => node.scrollBy(0, {scroll_amount})")
            
            time.sleep(self.config["timeouts"]["scroll_wait"])
            try:
                self.page.wait_for_selector(self.config["selectors"]["message_item"], state="visible", timeout=self.config["timeouts"]["element_wait"])
            except: pass
            time.sleep(self.config["timeouts"]["render_wait"])
            
            page_index += 1
            if page_index > self.config["capture"]["max_pages"]:
                self.logger.warning("Max page limit exceeded.")
                break
                
        return new_last_id, page_index

    # --- Helper Methods ---
    def get_top_message_id(self):
        return self.page.evaluate(f"window.DiscordCapture.getTopMessageId('{self.config['selectors']['message_item']}')")

    def is_message_visible(self, msg_id):
        return self.page.evaluate(f"window.DiscordCapture.isMessageVisible('{msg_id}')")

    def trigger_loading_action(self, scroller):
        try:
            scroller.hover()
            self.page.mouse.wheel(0, -1000)
            time.sleep(0.5)
            scroller.evaluate("node => node.scrollTop = 0")
        except: pass

    def scroll_to_message(self, msg_id):
        self.page.evaluate(f"window.DiscordCapture.scrollToMessage('{msg_id}')")

    def calculate_next_scroll_top(self):
        scroller_sel = f'[{self.config["selectors"]["scroller_attr"]}="true"]'
        msg_sel = self.config["selectors"]["message_item"]
        return self.page.evaluate(f"window.DiscordCapture.calculateNextScrollTop('{scroller_sel}', '{msg_sel}')")

    def extract_messages(self, last_id):
        try:
            msg_sel = self.config["selectors"]["message_item"]
            content_prefix = self.config["selectors"]["message_content_id_prefix"]
            
            new_msgs = self.page.evaluate(f"window.DiscordCapture.extractMessages('{msg_sel}', '{content_prefix}')")
            
            for m in new_msgs:
                if m['id'] not in self.messages_data:
                    self.messages_data[m['id']] = m
        except Exception as e:
            self.logger.warning(f"Text extraction failed: {e}")

    def save_text_file(self, filename):
        try:
            with open(filename, "a", encoding="utf-8") as f:
                f.write(f"\n\n---\n## [Capture Session: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]\n")
                
                sorted_ids = sorted(self.messages_data.keys(), key=lambda x: int(x.split('-')[-1]) if '-' in x else 0)
                last_author = None
                
                for mid in sorted_ids:
                    msg = self.messages_data[mid]
                    author = msg.get('author', '')
                    if author:
                        f.write(f"\n### **{author}** <span style='color:grey; font-size:0.8em'>{msg.get('timestamp','')}</span>\n")
                        last_author = author
                    if msg.get('content'):
                        f.write(f"{msg.get('content')}\n")
            self.logger.info(f"Text saved: {filename}")
        except Exception as e:
            self.logger.error(f"Failed to save text: {e}")

    def get_channel_name(self):
        try:
            return self.page.evaluate("window.DiscordCapture.getChannelName()")
        except:
            return "Unknown Channel"

    def run(self, url, output_file, output_dir):
        if output_dir is None:
            output_dir = f"discord_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        os.makedirs(output_dir, exist_ok=True)
        
        output_path = os.path.join(output_dir, os.path.basename(output_file))
        filename_base, _ = os.path.splitext(output_path)

        try:
            self.setup_browser(headless=self.config["browser"]["headless"])
            self.navigate_and_wait_login(url)
            
            scroller = self.find_scroller()
            if not scroller:
                self.page.screenshot(path=output_path, full_page=False)
                return

            # Load metadata
            self.metadata = self._load_metadata()
            channel_id = url.split('/')[-1]
            last_info = self.metadata.get(channel_id, {})
            last_captured_id = last_info.get("last_message_id")
            last_file_index = last_info.get("last_file_index", 0)

            # Phase 1: Loading
            self.load_history(scroller, last_captured_id)

            # Phase 2: Capture
            new_last_id, final_index = self.capture_loop(scroller, output_path, last_file_index + 1, last_captured_id)

            # Save results
            self.save_text_file(filename_base + ".md")
            self.save_page_mhtml(filename_base + "_final.mhtml")

            # Update metadata
            if new_last_id:
                self.metadata[channel_id] = {
                    "channel_name": self.get_channel_name(),
                    "last_message_id": new_last_id,
                    "last_file_index": final_index - 1,
                    "last_updated": datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                }
                self._save_metadata(self.metadata)
                self.logger.info("Metadata updated.")

        except Exception as e:
            self.logger.critical(f"Fatal Error during execution: {e}")
            self.handle_error(f"Fatal Error: {e}")
        finally:
            if self.context:
                self.context.close()
            if self.browser:
                self.browser.stop()

def main():
    parser = argparse.ArgumentParser(description="Discord Channel Capture Tool")
    parser.add_argument("-u", "--url", help="Target Discord Channel URL", required=False)
    parser.add_argument("-o", "--out", help="Output filename", default="capture.png")
    parser.add_argument("-d", "--dir", help="Output directory", required=False)
    parser.add_argument("-l", "--log", help="Log file path", required=False)
    
    args = parser.parse_args()
    
    target_url = args.url
    if not target_url:
        target_url = input("Enter Discord Channel URL: ").strip()

    if not target_url.startswith("http"):
        print("[Error] Please enter a valid URL.")
        return

    capturer = DiscordCapturer(log_file=args.log)
    capturer.run(target_url, args.out, args.dir)

if __name__ == "__main__":
    main()
