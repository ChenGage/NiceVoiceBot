import os
import time
import threading
import json
import shutil
import urllib.request
import ssl
import platform
import subprocess
import csv
import io
from datetime import datetime

# 🟢 UI 库加载
import tkinter as tk
from tkinter import messagebox, filedialog
try:
    import ttkbootstrap as ttk
    from ttkbootstrap.constants import *
    from ttkbootstrap.scrolled import ScrolledText
    USE_MODERN_UI = True
except ImportError:
    import tkinter.ttk as ttk
    from tkinter.scrolledtext import ScrolledText
    USE_MODERN_UI = False
    print("⚠️ 未检测到 ttkbootstrap，已降级为原生界面")

    # 伪装类兼容
    class StyleWrapper:
        def __init__(self, widget_class): self.widget_class = widget_class
        def __call__(self, master=None, **kwargs):
            if 'bootstyle' in kwargs: del kwargs['bootstyle']
            return self.widget_class(master, **kwargs)
    ttk.Button = StyleWrapper(ttk.Button)
    ttk.Label = StyleWrapper(ttk.Label)
    ttk.Frame = StyleWrapper(ttk.Frame)
    ttk.Labelframe = StyleWrapper(ttk.Labelframe)
    ttk.Entry = StyleWrapper(ttk.Entry)
    ttk.Combobox = StyleWrapper(ttk.Combobox)
    ttk.Treeview = StyleWrapper(ttk.Treeview)
    ttk.Scrollbar = StyleWrapper(ttk.Scrollbar)
    ttk.Progressbar = StyleWrapper(ttk.Progressbar)

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys 
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import UnexpectedAlertPresentException, NoAlertPresentException
from webdriver_manager.chrome import ChromeDriverManager

# SSL 修复
ssl._create_default_https_context = ssl._create_unverified_context

# --- 全局配置 ---
CURRENT_DIR = os.getcwd()
PROFILE_DIR = os.path.join(CURRENT_DIR, "NiceVoice_UserData_Final")
DATA_FILE = os.path.join(CURRENT_DIR, "my_voices.json")
CONFIG_FILE = os.path.join(CURRENT_DIR, "config.json") 

# JS 侦探
JS_API_SNIFFER = """
(function() {
    if (!window.hasOwnProperty('_MY_VOICE_DATA')) window._MY_VOICE_DATA = null;
    if (!window.hasOwnProperty('_GEN_RESULT')) window._GEN_RESULT = null;
    function handleResponse(url, text) {
        try {
            if (url.includes('getRefAudioList')) { window._MY_VOICE_DATA = JSON.parse(text); }
            if (url.includes('getItemByTaskSn')) {
                const data = JSON.parse(text);
                if (data && data.data && data.data.status === 2) { window._GEN_RESULT = data.data; }
            }
        } catch(e) {}
    }
    const originalOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function(method, url) {
        this.addEventListener('load', function() { handleResponse(url, this.responseText); });
        originalOpen.apply(this, arguments);
    };
    const originalFetch = window.fetch;
    window.fetch = async (...args) => {
        const url = args[0] ? args[0].toString() : '';
        const response = await originalFetch(...args);
        const clone = response.clone();
        clone.text().then(text => handleResponse(url, text));
        return response;
    };
})();
"""

class NiceVoiceApp:
    def __init__(self, root):
        self.root = root
        self.root.title("NiceVoice 智能工作台 (Mac修复版)")
        self.root.geometry("1150x850")
        
        self.driver = None
        self.voice_list = [] 
        self.tasks_data = [] 
        self.save_dir = os.path.join(CURRENT_DIR, "Saved_Audio") 
        
        # --- 界面构建 ---
        self.setup_ui()
        
        # --- 初始化 ---
        self.load_config()
        self.load_local_voices()
        
        if self.check_ffmpeg():
            self.lbl_status_badge.config(text="FFmpeg 正常", bootstyle="success" if USE_MODERN_UI else "")
        else:
            self.lbl_status_badge.config(text="未检测到 FFmpeg", bootstyle="danger" if USE_MODERN_UI else "")

    def setup_ui(self):
        # 1. 顶部 Header
        header = ttk.Frame(self.root, padding=15)
        header.pack(fill="x")
        
        ttk.Label(header, text="NiceVoice 批量配音", font=("微软雅黑", 16, "bold"), bootstyle="primary").pack(side="left")
        self.lbl_status_badge = ttk.Label(header, text="初始化...", font=("Arial", 9), bootstyle="secondary")
        self.lbl_status_badge.pack(side="left", padx=15)

        path_frame = ttk.Frame(header)
        path_frame.pack(side="right")
        self.entry_path = ttk.Entry(path_frame, width=30)
        self.entry_path.pack(side="left", padx=5)
        ttk.Button(path_frame, text="📂", width=3, command=self.choose_directory, bootstyle="secondary-outline").pack(side="left")

        # 2. 工具栏
        toolbar = ttk.Labelframe(self.root, text=" 操作台 ", padding=10, bootstyle="info")
        toolbar.pack(fill="x", padx=15, pady=5)
        
        ttk.Button(toolbar, text="📥 粘贴 Excel 数据", command=self.import_from_clipboard, bootstyle="success").pack(side="left", padx=5)
        ttk.Button(toolbar, text="⚡️ 更新音色库", command=self.thread_fetch_voices, bootstyle="info-outline").pack(side="left", padx=5)
        ttk.Button(toolbar, text="🔓 登录账号", command=self.thread_login, bootstyle="warning-outline").pack(side="left", padx=5)
        
        batch_area = ttk.Frame(toolbar)
        batch_area.pack(side="right")
        ttk.Label(batch_area, text="批量设置选中行:").pack(side="left", padx=5)
        self.combo_batch = ttk.Combobox(batch_area, state="readonly", width=20, bootstyle="primary")
        self.combo_batch.pack(side="left", padx=5)
        ttk.Button(batch_area, text="应用", command=self.batch_apply_voice, bootstyle="primary").pack(side="left")

        # 3. 表格区域
        table_frame = ttk.Frame(self.root, padding=15)
        table_frame.pack(fill="both", expand=True)
        
        t_ctrl = ttk.Frame(table_frame)
        t_ctrl.pack(fill="x", pady=(0,5))
        
        # 🟢 智能全选/全不选按钮
        self.btn_select_toggle = ttk.Button(t_ctrl, text="☑ 全选 / 全不选", command=self.toggle_select_all, width=15, bootstyle="secondary-outline")
        self.btn_select_toggle.pack(side="left")
        
        ttk.Button(t_ctrl, text="🗑️ 清空列表", command=self.clear_table, bootstyle="danger-link").pack(side="right")

        columns = ("check", "id", "status", "voice", "text")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="none", bootstyle="info")
        
        self.tree.heading("check", text="选")
        self.tree.heading("id", text="序号")
        self.tree.heading("status", text="状态")
        self.tree.heading("voice", text="配音角色 (点击修改)")
        self.tree.heading("text", text="文案预览")
        
        self.tree.column("check", width=40, anchor="center", stretch=False)
        self.tree.column("id", width=50, anchor="center", stretch=False)
        self.tree.column("status", width=100, anchor="center", stretch=False)
        self.tree.column("voice", width=200, anchor="w")
        self.tree.column("text", width=600, anchor="w")
        
        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview, bootstyle="round")
        self.tree.configure(yscroll=vsb.set)
        
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        
        self.tree.bind("<Button-1>", self.on_tree_click)

        # 4. 底部 Footer
        footer = ttk.Frame(self.root, padding=20)
        footer.pack(fill="x", side="bottom")
        
        self.progress = ttk.Progressbar(footer, mode='determinate', bootstyle="success-striped")
        self.progress.pack(fill="x", pady=(0, 10))
        
        self.lbl_info = ttk.Label(footer, text="等待操作...", bootstyle="secondary")
        self.lbl_info.pack(side="left")
        
        self.btn_run = ttk.Button(footer, text="🚀 开始批量生产", width=25, command=self.thread_run_task, bootstyle="success")
        self.btn_run.pack(side="right")

    # --- 🟢 核心修复逻辑 ---
    
    def load_local_voices(self):
        if os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, "r", encoding="utf-8") as f:
                    self.voice_list = json.load(f)
                if self.voice_list:
                    self.combo_batch['values'] = self.voice_list
                    self.combo_batch.current(0)
                    self.lbl_info.config(text=f"已缓存 {len(self.voice_list)} 个音色")
            except: pass

    def toggle_select_all(self):
        """单按钮全选/反选"""
        if not self.tasks_data: return
        
        # 只要有没勾选的，就执行全选；否则执行全不选
        has_unchecked = any(not t['checked'] for t in self.tasks_data)
        new_state = True if has_unchecked else False
        
        for i, task in enumerate(self.tasks_data):
            task['checked'] = new_state
            self.refresh_row_visual(i)
            
        self.btn_select_toggle.config(text="☐ 全不选" if new_state else "☑ 全选")

    def on_tree_click(self, event):
        region = self.tree.identify("region", event.x, event.y)
        if region != "cell": return
        col = self.tree.identify_column(event.x)
        row_id = self.tree.identify_row(event.y)
        if not row_id: return
        
        idx = int(self.tree.item(row_id, "values")[1]) - 1 
        
        # 复选框列
        if col == "#1":
            self.tasks_data[idx]['checked'] = not self.tasks_data[idx]['checked']
            self.refresh_row_visual(idx)
            
        # 🟢 音色列 (修复Mac显示问题)
        elif col == "#4":
            if not self.voice_list: self.load_local_voices()
            if not self.voice_list:
                messagebox.showerror("无数据", "音色库为空！\n请先点击【⚡️ 更新音色库】。")
                return
            
            x, y, w, h = self.tree.bbox(row_id, col)
            
            # 🟢 关键修复：使用原生 tkinter 的 Combobox，不加 bootstyle
            # 这样可以避开 ttkbootstrap 在 Mac 上的渲染 bug
            import tkinter.ttk as native_ttk
            combo = native_ttk.Combobox(self.tree, values=self.voice_list, state="readonly")
            
            # 手动调整字体以匹配界面
            combo.configure(font=("Arial", 11))
            combo.place(x=x, y=y, width=w, height=h)
            
            curr = self.tasks_data[idx]['voice']
            if curr in self.voice_list: combo.set(curr)
            else: combo.set(self.voice_list[0])
            
            # 自动弹出：改用 Down 键，更稳定
            try: combo.event_generate('<Down>')
            except: pass
            
            def save_selection(_):
                self.tasks_data[idx]['voice'] = combo.get()
                self.refresh_row_visual(idx)
                combo.destroy()
            
            combo.bind("<<ComboboxSelected>>", save_selection)
            combo.bind("<FocusOut>", lambda _: combo.destroy())
            combo.focus_set()

    def refresh_row_visual(self, idx):
        if idx >= len(self.tasks_data): return
        data = self.tasks_data[idx]
        children = self.tree.get_children()
        if idx < len(children):
            item = children[idx]
            check = "☑" if data['checked'] else "☐"
            clean_text = data['text'].replace("\n", " ").replace("\r", "")
            preview = clean_text[:50] + ("..." if len(clean_text)>50 else "")
            self.tree.item(item, values=(check, data['id'], data['status'], data['voice'], preview))

    def import_from_clipboard(self):
        try:
            try: raw = self.root.clipboard_get()
            except: return messagebox.showwarning("提示", "剪贴板是空的")
            if not raw.strip(): return
            
            f = io.StringIO(raw)
            reader = csv.reader(f, delimiter='\t')
            tasks = []
            for r in reader:
                if r and r[0].strip(): tasks.append(r[0].strip())
            
            if not tasks: # CSV 兜底
                f.seek(0)
                reader = csv.reader(f)
                for r in reader: 
                    if r and r[0].strip(): tasks.append(r[0].strip())
            
            if not tasks: return messagebox.showwarning("失败", "未能识别有效数据")
            
            def_voice = "请选择"
            if self.combo_batch.get(): def_voice = self.combo_batch.get()
            elif self.voice_list: def_voice = self.voice_list[0]
            
            start_id = len(self.tasks_data) + 1
            for i, txt in enumerate(tasks):
                t = {"id": start_id + i, "checked": True, "text": txt, "voice": def_voice, "status": "等待"}
                self.tasks_data.append(t)
                clean = txt.replace("\n", " ")[:50]
                self.tree.insert("", "end", values=("☑", t['id'], "等待", def_voice, clean))
            
            self.lbl_info.config(text=f"成功导入 {len(tasks)} 条任务")
        except Exception as e:
            messagebox.showerror("错误", f"导入异常: {e}")

    def batch_apply_voice(self):
        v = self.combo_batch.get()
        if not v: return messagebox.showwarning("提示", "请先在下拉框选一个音色")
        cnt = 0
        for i, t in enumerate(self.tasks_data):
            if t['checked']:
                t['voice'] = v
                self.refresh_row_visual(i)
                cnt += 1
        if cnt == 0: messagebox.showinfo("提示", "请先勾选任务")
        else: self.lbl_info.config(text=f"已更新 {cnt} 条任务")

    def clear_table(self):
        self.tree.delete(*self.tree.get_children())
        self.tasks_data = []
        self.lbl_info.config(text="列表已清空")
        self.btn_select_toggle.config(text="☑ 全选 / 全不选")

    # --- 执行逻辑 ---
    def action_run_task(self):
        active = [t for t in self.tasks_data if t['checked']]
        if not active: return messagebox.showwarning("提示", "请至少勾选一条任务")
        
        for t in active:
            if not t['voice'] or "请选择" in t['voice']:
                return messagebox.showwarning("提示", f"ID {t['id']} 未设置音色！")
        
        save_path_root = self.entry_path.get()
        if not os.path.exists(save_path_root):
            try: os.makedirs(save_path_root)
            except: return messagebox.showerror("错误", "保存路径无效")
            
        batch_dir = os.path.join(save_path_root, f"Batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
        if not os.path.exists(batch_dir): os.makedirs(batch_dir)
        
        self.progress['maximum'] = len(active)
        self.progress['value'] = 0
        
        try:
            self.btn_run.config(state="disabled", text="🚀 运行中...")
            self.driver = self.get_driver()
            self.driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": JS_API_SNIFFER})
            self.driver.get("https://nicevoice.org/")
            WebDriverWait(self.driver, 20).until(EC.element_to_be_clickable((By.ID, "clone"))).click()
            time.sleep(2)
            
            last_v = None
            done_cnt = 0
            
            for i, task in enumerate(self.tasks_data):
                if not task['checked']: continue
                
                try:
                    item_id = self.tree.get_children()[i]
                    self.tree.see(item_id)
                except: pass
                
                task['status'] = "⏳ 处理中"
                self.refresh_row_visual(i)
                
                if task['voice'] != last_v:
                    self.lbl_info.config(text=f"切换音色: {task['voice']}")
                    if self.switch_voice_core(task['voice']):
                        last_v = task['voice']
                    else:
                        task['status'] = "❌ 音色无效"
                        self.refresh_row_visual(i)
                        done_cnt += 1
                        self.progress['value'] = done_cnt
                        continue
                
                self.lbl_info.config(text=f"生成任务 ID: {task['id']}")
                if self.generate_audio_core(task['text'], batch_dir, task['id']):
                    task['status'] = "✅ 完成"
                else:
                    task['status'] = "❌ 失败"
                
                self.refresh_row_visual(i)
                done_cnt += 1
                self.progress['value'] = done_cnt
                time.sleep(1)
            
            try: os.system(f"open '{batch_dir}'")
            except: pass
            messagebox.showinfo("完成", "批量任务已处理完毕")
            
        except Exception as e:
            messagebox.showerror("错误", str(e))
            self.cleanup_driver()
        finally:
            self.btn_run.config(state="normal", text="🚀 开始批量生产")
            self.progress['value'] = 0

    def switch_voice_core(self, v_name):
        try:
            try:
                btn = self.driver.find_element(By.XPATH, "//button[contains(text(),'更换声音')] | //div[contains(text(),'更换声音')]")
                self.driver.execute_script("arguments[0].click();", btn)
                time.sleep(1.5)
            except: pass
            
            clean = v_name.replace(".MP3","").replace(".mp3","").replace(".WAV","")
            xpath = f"//*[contains(text(), '{clean}')]/ancestor::div[count(.//button[contains(text(), '使用')]) > 0][1]//button[contains(text(), '使用')]"
            
            tar = WebDriverWait(self.driver, 5).until(EC.presence_of_element_located((By.XPATH, xpath)))
            self.driver.execute_script("arguments[0].scrollIntoView({behavior:'auto',block:'center'});", tar)
            time.sleep(0.5)
            
            try:
                self.driver.execute_script("arguments[0].click();", tar)
                time.sleep(1)
                if self.handle_alert(): return False
                return True
            except UnexpectedAlertPresentException:
                self.handle_alert()
                return False
        except: 
            self.handle_alert()
            return False

    def generate_audio_core(self, text, out_dir, tid):
        chunks = self.split_text(text)
        files = []
        tmp = os.path.join(out_dir, "temp")
        if not os.path.exists(tmp): os.makedirs(tmp)
        
        for j, c in enumerate(chunks):
            self.handle_alert()
            self.driver.execute_script("window._GEN_RESULT = null;")
            
            try:
                box = self.driver.find_element(By.XPATH, "//textarea")
                box.click()
                time.sleep(0.2)
                box.send_keys(Keys.COMMAND if platform.system()=="Darwin" else Keys.CONTROL, "a")
                time.sleep(0.1)
                box.send_keys(Keys.BACK_SPACE)
                time.sleep(0.1)
                box.send_keys(c)
                time.sleep(0.2)
                self.driver.execute_script("arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", box)
                
                gen = self.driver.find_element(By.XPATH, "//button[contains(text(),'生成配音')]")
                if self.driver.execute_script("return arguments[0].disabled || arguments[0].classList.contains('disabled');", gen):
                    box.click(); box.send_keys(" "); time.sleep(0.5)
                self.driver.execute_script("arguments[0].click();", gen)
            except: return False
            
            url = None
            for _ in range(120):
                time.sleep(1)
                res = self.driver.execute_script("return window._GEN_RESULT;")
                if res and 'audioUrl' in res:
                    url = res['audioUrl']
                    break
            
            if url:
                fp = os.path.join(tmp, f"{tid}_p{j}.mp3")
                try:
                    urllib.request.urlretrieve(url, fp)
                    files.append(fp)
                except: pass
            else:
                self.handle_alert()
            time.sleep(1.5)
            
        if files:
            clean_name = text[:10].replace("\n","").strip()
            final_n = f"{tid:02d}_{clean_name}.mp3"
            dest = os.path.join(out_dir, final_n)
            if self.ffmpeg_merge(files, dest):
                for f in files: 
                    try: os.remove(f)
                    except: pass
                return True
            else:
                for f in files: shutil.move(f, out_dir)
                return False
        return False

    def handle_alert(self):
        try:
            self.driver.switch_to.alert.accept()
            time.sleep(1)
            return True
        except: return False

    def ffmpeg_merge(self, files, out):
        if not self.check_ffmpeg(): return False
        lst = os.path.join(os.path.dirname(out), "l.txt")
        try:
            with open(lst, "w", encoding="utf-8") as f:
                for p in files:
                    safe = p.replace("'", "'\\''")
                    f.write(f"file '{safe}'\n")
            subprocess.run(["ffmpeg", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-y", out], 
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            os.remove(lst)
            return True
        except: return False

    def split_text(self, text, limit=900):
        c = []
        text = text.replace("　", " ").strip()
        while len(text) > limit:
            idx = text.rfind("\n", 0, limit)
            if idx == -1: idx = text.rfind("。", 0, limit)
            if idx == -1: idx = limit
            c.append(text[:idx+1].strip())
            text = text[idx+1:]
        if text.strip(): c.append(text.strip())
        return c

    def check_ffmpeg(self):
        try:
            subprocess.run(["ffmpeg", "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            return True
        except: return False

    # --- 线程与驱动 ---
    def thread_login(self): threading.Thread(target=self.action_login).start()
    def thread_fetch_voices(self): threading.Thread(target=self.action_fetch_voices).start()
    def thread_run_task(self): threading.Thread(target=self.action_run_task).start()

    def get_driver(self):
        self.cleanup_driver()
        self.force_unlock_profile()
        o = Options()
        o.add_argument(f"--user-data-dir={PROFILE_DIR}")
        o.add_argument("--disable-gpu")
        o.add_argument("--no-sandbox")
        o.add_argument("--remote-debugging-port=0")
        o.add_experimental_option("excludeSwitches", ["enable-automation"])
        self.driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=o)
        return self.driver

    def cleanup_driver(self):
        if self.driver: 
            try: self.driver.quit()
            except: pass
            self.driver = None

    def force_unlock_profile(self):
        for l in ["SingletonLock", "SingletonCookie"]:
            try: shutil.rmtree(os.path.join(PROFILE_DIR, l), ignore_errors=True)
            except: pass

    def action_login(self):
        try:
            self.driver = self.get_driver()
            self.driver.get("https://nicevoice.org/")
            messagebox.showinfo("提示", "登录完成后关闭浏览器窗口即可")
        except Exception as e: self.lbl_info.config(text=f"登录误: {e}")

    def action_fetch_voices(self):
        try:
            self.driver = self.get_driver()
            self.driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": JS_API_SNIFFER})
            self.driver.get("https://nicevoice.org/")
            WebDriverWait(self.driver, 20).until(EC.element_to_be_clickable((By.ID, "clone"))).click()
            d = None
            for _ in range(20):
                time.sleep(0.5)
                res = self.driver.execute_script("return window._MY_VOICE_DATA;")
                if res: d = res; break
            if d:
                n = set()
                def ext(obj):
                    if isinstance(obj, dict):
                        if "referenceName" in obj: n.add(obj["referenceName"])
                        for v in obj.values(): ext(v)
                    elif isinstance(obj, list):
                        for i in obj: ext(i)
                ext(d)
                self.voice_list = sorted([x for x in n if x])
                self.save_local_voices(self.voice_list)
                self.combo_batch['values'] = self.voice_list
                messagebox.showinfo("成功", f"获取到 {len(self.voice_list)} 个音色")
                self.driver.quit()
            else:
                messagebox.showwarning("失败", "未抓取到数据")
                self.driver.quit()
        except Exception as e:
            self.lbl_info.config(text=f"获取失败: {e}")
            self.cleanup_driver()

    # --- 配置 ---
    def save_config(self):
        try:
            with open(CONFIG_FILE, "w") as f: json.dump({"save_dir": self.save_dir}, f)
        except: pass
    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f: 
                    self.save_dir = json.load(f).get("save_dir", self.save_dir)
            except: pass
        self.entry_path.insert(0, self.save_dir)
    def save_local_voices(self, v):
        try:
            with open(DATA_FILE, "w", encoding="utf-8") as f: json.dump(v, f)
        except: pass
    def choose_directory(self):
        p = filedialog.askdirectory()
        if p:
            self.save_dir = p
            self.entry_path.delete(0, tk.END)
            self.entry_path.insert(0, p)
            self.save_config()

if __name__ == "__main__":
    if USE_MODERN_UI:
        root = ttk.Window(themename="cosmo")
    else:
        root = tk.Tk()
    app = NiceVoiceApp(root)
    root.mainloop()