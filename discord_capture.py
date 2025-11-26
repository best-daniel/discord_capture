import os
import time
import argparse
import json
from datetime import datetime
from playwright.sync_api import sync_playwright

class DiscordCapturer:
    def __init__(self, config_path="config.json"):
        self.config = self._load_config(config_path)
        self.browser = None
        self.context = None
        self.page = None
        self.metadata = {}
        self.messages_data = {}
        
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
            print(f"[Warning] 메타데이터 저장 실패: {e}")

    def handle_error(self, error_msg):
        """에러 발생 시 로그와 스크린샷/MHTML 저장"""
        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            log_dir = os.path.join(os.getcwd(), self.config["paths"]["error_log_dir"], timestamp)
            os.makedirs(log_dir, exist_ok=True)
            
            print(f"[!] 에러 발생! 로그 저장 중: {log_dir}")
            
            with open(os.path.join(log_dir, "error.txt"), "w", encoding="utf-8") as f:
                f.write(str(error_msg))
                
            if self.page:
                try:
                    self.page.screenshot(path=os.path.join(log_dir, "error_screenshot.png"), full_page=False, timeout=5000)
                    self.save_page_mhtml(os.path.join(log_dir, "error_context.mhtml"))
                except Exception as e:
                    print(f"[!] 에러 스크린샷/MHTML 캡처 실패: {e}")
        except Exception as e:
            print(f"[!] 에러 핸들링 중 추가 오류: {e}")

    def save_page_mhtml(self, filepath):
        """페이지 전체(CSS, JS 포함)를 MHTML 포맷으로 저장"""
        try:
            client = self.page.context.new_cdp_session(self.page)
            data = client.send("Page.captureSnapshot", {"format": "mhtml"})
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(data['data'])
            print(f"[*] 페이지 전체 저장 완료 (MHTML): {filepath}")
        except Exception as e:
            print(f"[Warning] MHTML 저장 실패: {e}")
            try:
                with open(filepath.replace(".mhtml", ".html"), "w", encoding="utf-8") as f:
                    f.write(self.page.content())
                print(f"[*] 일반 HTML로 대체 저장 완료.")
            except:
                pass

    def save_page_html(self, filepath):
        """페이지 소스를 HTML 포맷으로 저장"""
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(self.page.content())
            print(f"[*] 페이지 소스 저장 완료 (HTML): {filepath}")
        except Exception as e:
            print(f"[Warning] HTML 저장 실패: {e}")

    def setup_browser(self, headless=True):
        print("[*] 브라우저 실행 중...")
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
        
        # 스크립트 초기화 등록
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
            # CSP 우회를 위해 add_init_script 사용 (모든 페이지 로드 시 자동 주입)
            self.context.add_init_script(script=js_content)
            print("[*] 외부 스크립트(scripts.js) 초기화 등록 완료.")

    def navigate_and_wait_login(self, url):
        print(f"[*] 이동: {url}")
        self.page.goto(url)
        time.sleep(self.config["timeouts"]["page_load"])
        
        if "/channels/" not in self.page.url:
            print("\n" + "="*50)
            print(" [!] 현재 채널 화면이 아닙니다. (로그인 필요 가능성)")
            print(" [!] 브라우저 창에서 로그인을 완료하고 채널 화면으로 이동해주세요.")
            print(" [!] 채널 화면(URL에 '/channels/' 포함)으로 이동할 때까지 대기합니다...")
            print("="*50 + "\n")
            
            try:
                self.page.wait_for_url("**/channels/**", timeout=0)
                print("[*] 로그인 및 채널 진입 감지됨!")
            except Exception as e:
                print(f"[Error] 대기 중 오류 발생: {e}")
                raise e

        print(f"[*] 화면 안정화 및 로딩 대기 중 ({self.config['timeouts']['stabilize']}초)...")
        time.sleep(self.config["timeouts"]["stabilize"])
        
        # 페이지 로드 후 스크립트 주입 (add_init_script로 대체됨)
        # self.inject_scripts()

    def find_scroller(self):
        print("[*] 채팅 리스트 탐색 및 스크롤러 식별 중...")
        chat_list_sel = self.config["selectors"]["chat_list"]
        
        try:
            chat_list = self.page.locator(chat_list_sel)
            chat_list.wait_for(state="attached", timeout=self.config["timeouts"]["element_wait"])
            chat_list.click()
            
            # 외부 스크립트 함수 호출
            scroller_found = self.page.evaluate(f"window.DiscordCapture.findScroller('{chat_list_sel}')")
            
            if not scroller_found:
                print("[Warning] 스크롤 요소를 찾지 못했습니다.")
                return None
                
            return self.page.locator(f'[{self.config["selectors"]["scroller_attr"]}="true"]')
            
        except Exception as e:
            print(f"[Error] 스크롤러 탐색 실패: {e}")
            return None

    def load_history(self, scroller, last_captured_id):
        print("[*] Phase 1: 과거 메시지 로딩 시작 (Smart Mode)...")
        
        no_change_count = 0
        max_no_change = self.config["scroll"]["max_no_change"]
        reached_last_capture = False
        
        while True:
            prev_height = scroller.evaluate("node => node.scrollHeight")
            prev_top_msg_id = self.get_top_message_id()
            
            # 중복 체크
            if last_captured_id and self.is_message_visible(last_captured_id):
                print(f"[*] 이전 캡처 지점({last_captured_id})을 발견했습니다! 로딩을 멈춥니다.")
                reached_last_capture = True
                break

            # 로딩 트리거
            scroller.evaluate("node => node.scrollTop = 0")
            
            # 변화 감지
            loaded = False
            for _ in range(10):
                time.sleep(self.config["scroll"]["history_poll_interval"])
                curr_height = scroller.evaluate("node => node.scrollHeight")
                curr_top_msg_id = self.get_top_message_id()
                
                if curr_height > prev_height or curr_top_msg_id != prev_top_msg_id:
                    print(f"[*] 로딩 성공! (Height: {prev_height} -> {curr_height})")
                    loaded = True
                    no_change_count = 0
                    break
            
            if loaded: continue
            
            # 정체 처리
            no_change_count += 1
            print(f"[*] 로딩 정체... ({no_change_count}/{max_no_change})")
            
            self.trigger_loading_action(scroller)
            
            if no_change_count >= 3:
                time.sleep(10)
            else:
                time.sleep(2)
            
            if no_change_count >= max_no_change:
                print("[*] 더 이상 과거 내역 로딩 불가 (Top 도달).")
                break
        
        # 위치 조정
        if reached_last_capture and last_captured_id:
            print(f"[*] 이전 캡처 지점으로 스크롤 이동 중...")
            self.scroll_to_message(last_captured_id)
        else:
            scroller.evaluate("node => node.scrollTop = 0")
        
        time.sleep(self.config["timeouts"]["scroll_wait"])

    def capture_loop(self, scroller, output_base, start_index, last_captured_id):
        print("[*] Phase 2: 캡처 및 데이터 추출 시작...")
        
        page_index = start_index
        last_scroll_top = -1
        stuck_attempts = 0
        new_last_id = last_captured_id
        
        filename_base, ext = os.path.splitext(output_base)
        viewport_height = self.page.viewport_size['height']
        
        while True:
            # 상태 확인
            current_scroll_top = int(scroller.evaluate("node => node.scrollTop"))
            scroll_height = int(scroller.evaluate("node => node.scrollHeight"))
            client_height = int(scroller.evaluate("node => node.clientHeight"))
            max_scroll_top = scroll_height - client_height
            
            current_filename = f"{filename_base}_{page_index:03d}{ext}"
            print(f"[*] 캡처 중: {current_filename} (위치: {current_scroll_top}/{max_scroll_top})")
            
            # 텍스트 추출
            self.extract_messages(new_last_id)
            # 최신 ID 갱신 (추출된 메시지 중 가장 마지막 것)
            if self.messages_data:
                # ID는 문자열이지만 시간순 정렬 가능하다고 가정 (Snowflake)
                # 여기서는 단순히 수집된 키 중 마지막 것을 취함 (정렬 필요)
                sorted_ids = sorted(self.messages_data.keys(), key=lambda x: int(x.split('-')[-1]) if '-' in x else 0)
                if sorted_ids:
                    new_last_id = sorted_ids[-1]

            # 스크린샷
            try:
                self.page.screenshot(
                    path=current_filename, 
                    full_page=False, 
                    timeout=self.config["timeouts"]["screenshot"], 
                    animations="disabled"
                )
            except Exception as e:
                print(f"[Error] 캡처 실패: {e}")
                self.handle_error(f"Screenshot Failed: {e}")

            # HTML 저장
            self.save_page_html(f"{filename_base}_{page_index:03d}.html")

            # 종료 조건
            if current_scroll_top >= (max_scroll_top - 5):
                print("[*] 스크롤 끝 도달.")
                break
            
            # 정체 체크
            if current_scroll_top == last_scroll_top and page_index > 1:
                stuck_attempts += 1
                if stuck_attempts >= self.config["scroll"]["max_stuck_attempts"]:
                    print("[*] 스크롤 이동 불가로 종료.")
                    break
                time.sleep(5)
            else:
                stuck_attempts = 0
            
            last_scroll_top = current_scroll_top
            
            # 다음 페이지 이동 (Smart Scroll)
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
                print("[Warning] 최대 페이지 수 초과.")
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
        # 주의: message_item selector는 'li[id^="chat-messages-"]' 형태여야 함
        # scripts.js에서는 querySelectorAll을 쓰므로 CSS selector 그대로 전달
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
            print(f"[Warning] 텍스트 추출 실패: {e}")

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
            print(f"[*] 텍스트 저장 완료: {filename}")
        except Exception as e:
            print(f"[Error] 텍스트 저장 실패: {e}")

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

            # 메타데이터 로드
            self.metadata = self._load_metadata()
            channel_id = url.split('/')[-1]
            last_info = self.metadata.get(channel_id, {})
            last_captured_id = last_info.get("last_message_id")
            last_file_index = last_info.get("last_file_index", 0)

            # Phase 1: 로딩
            self.load_history(scroller, last_captured_id)

            # Phase 2: 캡처
            new_last_id, final_index = self.capture_loop(scroller, output_path, last_file_index + 1, last_captured_id)

            # 저장
            self.save_text_file(filename_base + ".md")
            self.save_page_mhtml(filename_base + "_final.mhtml")

            # 메타데이터 갱신
            if new_last_id:
                self.metadata[channel_id] = {
                    "channel_name": self.get_channel_name(),
                    "last_message_id": new_last_id,
                    "last_file_index": final_index - 1,
                    "last_updated": datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                }
                self._save_metadata(self.metadata)
                print(f"[*] 메타데이터 업데이트 완료.")

        except Exception as e:
            print(f"[Error] 실행 중 치명적 오류: {e}")
            self.handle_error(f"Fatal Error: {e}")
        finally:
            if self.context:
                self.context.close()
            if self.browser:
                self.browser.stop()

def main():
    parser = argparse.ArgumentParser(description="Discord Channel Capture Tool (Refactored)")
    parser.add_argument("-u", "--url", help="Target Discord Channel URL", required=False)
    parser.add_argument("-o", "--out", help="Output filename", default="capture.png")
    parser.add_argument("-d", "--dir", help="Output directory", required=False)
    
    args = parser.parse_args()
    
    target_url = args.url
    if not target_url:
        target_url = input("Discord 채널 URL을 입력하세요: ").strip()

    if not target_url.startswith("http"):
        print("[Error] 올바른 URL을 입력해주세요.")
        return

    capturer = DiscordCapturer()
    capturer.run(target_url, args.out, args.dir)

if __name__ == "__main__":
    main()
