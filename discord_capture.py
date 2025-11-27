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
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in config file: {e}")
        except Exception as e:
            raise RuntimeError(f"Failed to load config: {e}")

    def _load_metadata(self):
        meta_file = self.config["paths"]["meta_file"]
        if os.path.exists(meta_file):
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except json.JSONDecodeError:
                self.logger.warning(f"Metadata file ({meta_file}) is corrupted. Starting with empty metadata.")
                return {}
            except Exception as e:
                self.logger.error(f"Failed to load metadata: {e}")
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
            except Exception as e:
                self.logger.error(f"Fallback HTML save failed: {e}")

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
            try:
                with open(script_path, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception as e:
                self.logger.error(f"Failed to read scripts file ({script_path}): {e}")
                return ""
        else:
            self.logger.warning(f"Scripts file not found: {script_path}")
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

    def capture_loop_bottom_up(self, scroller, output_base, last_captured_id):
        self.logger.info("Phase 2: Starting Bottom-Up Capture (Newest -> Oldest)...")
        
        page_index = 1
        stuck_attempts = 0
        new_last_id = last_captured_id
        
        filename_base, ext = os.path.splitext(output_base)
        output_dir = os.path.dirname(output_base)
        viewport_height = self.page.viewport_size['height']
        
        # Start from the bottom
        self.logger.info("Scrolling to bottom to start...")
        scroller.evaluate("node => node.scrollTop = node.scrollHeight")
        time.sleep(2)

        while True:
            # Check status
            current_scroll_top = int(scroller.evaluate("node => node.scrollTop"))
            scroll_height = int(scroller.evaluate("node => node.scrollHeight"))
            
            # Generate Filename based on Top Message ID
            top_msg_id = self.get_top_message_id()
            safe_id = "".join(filter(str.isdigit, top_msg_id)) if top_msg_id else ""
            
            if safe_id:
                # 디렉토리 경로 포함
                current_filename = os.path.join(output_dir, f"{safe_id}{ext}")
                # Duplicate prevention
                if os.path.exists(current_filename):
                    current_filename = os.path.join(output_dir, f"{safe_id}_{page_index:03d}{ext}")
            else:
                current_filename = f"{filename_base}_{page_index:03d}{ext}"

            self.logger.info(f"Capturing: {current_filename} (Top: {current_scroll_top}, ID: {safe_id})")
            
            # Extract text and save immediately
            new_msgs = self.extract_messages(new_last_id)
            if new_msgs:
                self.save_text_file(filename_base + ".md", new_msgs)

            # Update latest ID (Since we are going backwards, we just collect everything. 
            # The 'last_message_id' in metadata usually tracks the *newest* message we have seen.
            # So we should update it if we find a newer message than what we have.)
            if self.messages_data:
                sorted_ids = sorted(self.messages_data.keys(), key=self._get_sort_key)
                if sorted_ids:
                    # If we are capturing for the first time or updating, the newest message is likely at the bottom of the first captured page.
                    # We should track the absolute newest ID encountered in this session.
                    current_max_id = sorted_ids[-1]
                    if not new_last_id or (self._get_sort_key(current_max_id) > self._get_sort_key(new_last_id)):
                        new_last_id = current_max_id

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
            self.save_page_html(f"{os.path.splitext(current_filename)[0]}.html")

            # Check if we reached the previous capture point
            if last_captured_id and self.is_message_visible(last_captured_id):
                self.logger.info(f"Reached previous capture point ({last_captured_id}). Stopping.")
                break

            # Check if we are at the top
            if current_scroll_top <= 0:
                # Try to load more history
                self.logger.info("Reached top. Checking for more history...")
                prev_height = scroller.evaluate("node => node.scrollHeight")
                
                # Trigger loading
                self.trigger_loading_action(scroller)
                time.sleep(2)
                
                curr_height = scroller.evaluate("node => node.scrollHeight")
                if curr_height <= prev_height:
                    stuck_attempts += 1
                    self.logger.info(f"No new history loaded. ({stuck_attempts}/3)")
                    if stuck_attempts >= 3:
                        self.logger.info("No more history to load. Stopping.")
                        break
                else:
                    self.logger.info("History loaded! Continuing...")
                    stuck_attempts = 0
                    # After loading, scrollTop might change. The browser usually keeps the scroll position relative to the content.
                    # We need to recalculate our position or just continue loop which will calculate next scroll.
                    continue

            # Move Up (Smart Scroll Reverse)
            prev_top = self.calculate_previous_scroll_top()
            if prev_top is not None:
                scroller.evaluate(f"node => node.scrollTop = {prev_top}")
            else:
                # Fallback: Scroll up by viewport - overlap
                scroll_amount = viewport_height - self.config["scroll"]["overlap"]
                scroller.evaluate(f"node => node.scrollBy(0, -{scroll_amount})")
            
            time.sleep(self.config["timeouts"]["scroll_wait"])
            try:
                self.page.wait_for_selector(self.config["selectors"]["message_item"], state="visible", timeout=self.config["timeouts"]["element_wait"])
            except: pass
            time.sleep(self.config["timeouts"]["render_wait"])
            
            page_index += 1
            if page_index > self.config["capture"]["max_pages"]:
                self.logger.warning("Max page limit exceeded.")
                break
                
        return new_last_id

    # --- Helper Methods ---
    def _get_sort_key(self, msg_id):
        """Extract digits from ID and return as integer for sorting"""
        try:
            nums = "".join(filter(str.isdigit, msg_id))
            return int(nums) if nums else 0
        except:
            return 0

    def get_top_message_id(self):
        scroller_sel = f'[{self.config["selectors"]["scroller_attr"]}="true"]'
        msg_sel = self.config["selectors"]["message_item"]
        return self.page.evaluate(f"window.DiscordCapture.getTopMessageId('{scroller_sel}', '{msg_sel}')")

    def is_message_visible(self, msg_id):
        try:
            return self.page.evaluate(f"window.DiscordCapture.isMessageVisible('{msg_id}')")
        except Exception as e:
            self.logger.warning(f"Failed to check message visibility: {e}")
            return False

    def trigger_loading_action(self, scroller):
        try:
            scroller.hover()
            self.page.mouse.wheel(0, -1000)
            time.sleep(0.5)
            scroller.evaluate("node => node.scrollTop = 0")
        except Exception as e:
            self.logger.warning(f"Failed to trigger loading action: {e}")

    def scroll_to_message(self, msg_id):
        self.page.evaluate(f"window.DiscordCapture.scrollToMessage('{msg_id}')")

    def calculate_next_scroll_top(self):
        try:
            scroller_sel = f'[{self.config["selectors"]["scroller_attr"]}="true"]'
            msg_sel = self.config["selectors"]["message_item"]
            return self.page.evaluate(f"window.DiscordCapture.calculateNextScrollTop('{scroller_sel}', '{msg_sel}')")
        except Exception as e:
            self.logger.warning(f"Smart scroll calculation failed (reverting to fixed scroll): {e}")
            return None

    def calculate_previous_scroll_top(self):
        try:
            scroller_sel = f'[{self.config["selectors"]["scroller_attr"]}="true"]'
            msg_sel = self.config["selectors"]["message_item"]
            overlap = self.config["scroll"]["overlap"]
            return self.page.evaluate(f"window.DiscordCapture.calculatePreviousScrollTop('{scroller_sel}', '{msg_sel}', {overlap})")
        except Exception as e:
            self.logger.warning(f"Smart scroll (reverse) calculation failed: {e}")
            return None

    def extract_messages(self, last_id):
        new_items = []
        try:
            msg_sel = self.config["selectors"]["message_item"]
            content_prefix = self.config["selectors"]["message_content_id_prefix"]
            
            extracted = self.page.evaluate(f"window.DiscordCapture.extractMessages('{msg_sel}', '{content_prefix}')")
            
            for m in extracted:
                if m['id'] not in self.messages_data:
                    self.messages_data[m['id']] = m
                    new_items.append(m)
        except Exception as e:
            self.logger.warning(f"Text extraction failed: {e}")
        
        return new_items

    def save_text_file(self, filename, messages):
        try:
            # Sort messages by ID to ensure order within the batch
            sorted_msgs = sorted(messages, key=lambda m: self._get_sort_key(m['id']))
            
            with open(filename, "a", encoding="utf-8") as f:
                # Add header only if file is empty
                if os.path.getsize(filename) == 0:
                    f.write(f"## [Capture Session: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]\n")

                for msg in sorted_msgs:
                    author = msg.get('author', '')
                    if author:
                        f.write(f"\n### **{author}** <span style='color:grey; font-size:0.8em'>{msg.get('timestamp','')}</span>\n")
                    if msg.get('content'):
                        f.write(f"{msg.get('content')}\n")
            
            self.logger.info(f"Text saved: {len(messages)} new messages.")
        except Exception as e:
            self.logger.error(f"Failed to save text: {e}")

    def get_channel_name(self):
        try:
            return self.page.evaluate("window.DiscordCapture.getChannelName()")
        except Exception as e:
            self.logger.warning(f"Failed to get channel name: {e}")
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

            # Phase 2: Capture (Bottom-Up) - No Phase 1 needed
            new_last_id = self.capture_loop_bottom_up(scroller, output_path, last_captured_id)

            # Save results (Final MHTML only, text is saved incrementally)
            self.save_page_mhtml(filename_base + "_final.mhtml")

            # Update metadata
            if new_last_id:
                self.metadata[channel_id] = {
                    "channel_name": self.get_channel_name(),
                    "last_message_id": new_last_id,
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
