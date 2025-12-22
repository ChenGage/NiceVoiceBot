import os
import json
import threading
import time
import shutil
import urllib.request
import subprocess
import platform
import urllib.parse
import ssl
import zipfile
import sys
import webbrowser
from datetime import datetime
from typing import List, Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys 
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import UnexpectedAlertPresentException, NoSuchWindowException, ElementNotInteractableException, ElementClickInterceptedException
from webdriver_manager.chrome import ChromeDriverManager

# --- 基础配置 ---
if getattr(sys, "frozen", False):
    CURRENT_DIR = os.path.dirname(sys.executable)
else:
    CURRENT_DIR = os.getcwd()

def get_app_data_dir():
    system = platform.system()
    if system == "Windows":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        if not base:
            base = os.path.expanduser("~")
        path = os.path.join(base, "NiceVoiceBot")
    elif system == "Darwin":
        path = os.path.expanduser("~/Library/Application Support/NiceVoiceBot")
    else:
        path = os.path.expanduser("~/.nicevoicebot")
    os.makedirs(path, exist_ok=True)
    return path

if getattr(sys, "frozen", False):
    DATA_DIR = get_app_data_dir()
else:
    DATA_DIR = CURRENT_DIR

PROFILE_DIR = os.path.join(DATA_DIR, "NiceVoice_UserData_Web")
SAVE_DIR = os.path.join(DATA_DIR, "Saved_Audio")
CACHE_FILE = os.path.join(DATA_DIR, "voices_cache.json")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(PROFILE_DIR, exist_ok=True)
os.makedirs(SAVE_DIR, exist_ok=True)

def resource_path(rel_path):
    base = getattr(sys, "_MEIPASS", CURRENT_DIR)
    return os.path.join(base, rel_path)

def resolve_ffmpeg_path():
    env_path = os.environ.get("NICEVOICE_FFMPEG", "").strip()
    if env_path and os.path.exists(env_path):
        return env_path
    candidates = [
        resource_path("bin/ffmpeg.exe" if os.name == "nt" else "bin/ffmpeg"),
        resource_path("ffmpeg.exe" if os.name == "nt" else "ffmpeg"),
        "ffmpeg",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return "ffmpeg"

def resolve_chromedriver_path():
    env_path = os.environ.get("NICEVOICE_CHROMEDRIVER", "").strip()
    if env_path and os.path.exists(env_path):
        return env_path
    candidates = [
        resource_path("bin/chromedriver.exe" if os.name == "nt" else "bin/chromedriver"),
        resource_path("chromedriver.exe" if os.name == "nt" else "chromedriver"),
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return ""

def resolve_chrome_binary():
    env_path = os.environ.get("NICEVOICE_CHROME", "").strip()
    if env_path and os.path.exists(env_path):
        return env_path
    candidates = [
        resource_path("bin/Chrome.app/Contents/MacOS/Google Chrome"),
        resource_path("bin/Chrome.app/Contents/MacOS/Google Chrome for Testing"),
        resource_path("bin/chrome.exe" if os.name == "nt" else "bin/chrome"),
        resource_path("chrome.exe" if os.name == "nt" else "chrome"),
        resource_path("bin/chromium.exe" if os.name == "nt" else "bin/chromium"),
        resource_path("chromium.exe" if os.name == "nt" else "chromium"),
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return ""

if not os.path.exists(SAVE_DIR): os.makedirs(SAVE_DIR)

if getattr(sys, "frozen", False):
    alt_static = os.path.join(CURRENT_DIR, "static")
    if os.path.exists(alt_static):
        STATIC_DIR = alt_static
    else:
        STATIC_DIR = resource_path("static")
else:
    STATIC_DIR = os.path.join(CURRENT_DIR, "static")

if not os.path.exists(STATIC_DIR):
    os.makedirs(STATIC_DIR, exist_ok=True)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/files", StaticFiles(directory=SAVE_DIR), name="files")

# --- 全局状态 ---
class GlobalState:
    driver = None
    voices = []
    is_running = False
    current_log = "等待操作..."
    progress = 0
    completed_files = {} 
    task_statuses = {}
    batch_name = ""
    batch_download = ""
    completed_meta = {}

state = GlobalState()

# 🟢 修复版 JS 监听器 - 使用队列机制
JS_API_SNIFFER = """
(function() {
    // 1. 结果队列（而不是单一变量）
    if (!window._AUDIO_QUEUE) {
        window._AUDIO_QUEUE = [];
    }
    
    // 2. 当前任务 SN（用于关联）
    if (!window._CURRENT_TASK_SN) {
        window._CURRENT_TASK_SN = null;
    }
    
    // 3. 清空队列的方法
    window.clearAudioQueue = function() {
        window._AUDIO_QUEUE = [];
        console.log('[JS] 队列已清空');
    };
    
    // 4. 设置当前任务的方法
    window.setCurrentTask = function(taskSn) {
        window._CURRENT_TASK_SN = taskSn;
        console.log('[JS] 当前任务:', taskSn);
    };
    
    // 5. 获取队列中最新结果的方法
    window.getLatestAudio = function() {
        if (window._AUDIO_QUEUE.length > 0) {
            var result = window._AUDIO_QUEUE[window._AUDIO_QUEUE.length - 1];
            console.log('[JS] 返回最新音频:', result);
            return result;
        }
        return null;
    };
    
    // 6. 拦截所有 HTTP 请求
    const originalOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function(method, url) {
        this.addEventListener('load', function() {
            try {
                const text = this.responseText;
                const json = JSON.parse(text);
                
                // 拦截音色列表
                if (url.includes('getRefAudioList')) {
                    window._MY_VOICE_DATA = json;
                    console.log('[JS] 捕获音色列表');
                }
                
                // 🟢 拦截生成请求，记录 taskSn
                if (url.includes('clone2/tts') && json.code === 200 && json.data && json.data.taskSn) {
                    window._CURRENT_TASK_SN = json.data.taskSn;
                    console.log('[JS] 捕获任务SN:', json.data.taskSn);
                }
                
                // 🟢 拦截状态查询，只保存成功的结果
                if (url.includes('getItemByTaskSn') && json.code === 200 && json.data) {
                    const data = json.data;
                    
                    // 只有状态为2（成功）且有音频URL时才加入队列
                    if (data.status === 2 && data.audioUrl) {
                        console.log('[JS] 音频生成成功:', data.audioUrl);
                        
                        // 加入队列（保留最近10个，防止内存泄漏）
                        window._AUDIO_QUEUE.push({
                            taskSn: data.taskSn,
                            audioUrl: data.audioUrl,
                            timestamp: Date.now()
                        });
                        
                        if (window._AUDIO_QUEUE.length > 10) {
                            window._AUDIO_QUEUE.shift();
                        }
                    }
                }
            } catch(e) {
                // 忽略解析错误
            }
        });
        
        originalOpen.apply(this, arguments);
    };
    
    // 7. 同时拦截 fetch（如果网站使用 fetch）
    const originalFetch = window.fetch;
    window.fetch = async function(...args) {
        const response = await originalFetch(...args);
        const url = args[0] ? args[0].toString() : '';
        
        // 克隆响应以避免消耗流
        const clone = response.clone();
        clone.text().then(text => {
            try {
                const json = JSON.parse(text);
                
                if (url.includes('clone2/tts') && json.code === 200 && json.data && json.data.taskSn) {
                    window._CURRENT_TASK_SN = json.data.taskSn;
                    console.log('[JS-Fetch] 捕获任务SN:', json.data.taskSn);
                }
                
                if (url.includes('getItemByTaskSn') && json.code === 200 && json.data) {
                    const data = json.data;
                    if (data.status === 2 && data.audioUrl) {
                        console.log('[JS-Fetch] 音频生成成功:', data.audioUrl);
                        window._AUDIO_QUEUE.push({
                            taskSn: data.taskSn,
                            audioUrl: data.audioUrl,
                            timestamp: Date.now()
                        });
                        if (window._AUDIO_QUEUE.length > 10) {
                            window._AUDIO_QUEUE.shift();
                        }
                    }
                }
            } catch(e) {}
        });
        
        return response;
    };
    
    console.log('[JS] NiceVoice API 监听器已就绪');
})();
"""

# 兼容旧名称，避免运行中变量不一致
JS_API_SNIFFER_FIXED = JS_API_SNIFFER

def split_text(text, limit=900):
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

def check_ffmpeg():
    try:
        ffmpeg_path = resolve_ffmpeg_path()
        subprocess.run([ffmpeg_path, "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return True
    except: return False

def merge_audio(files, out):
    if not check_ffmpeg() or not files: return False
    l = os.path.join(os.path.dirname(out), "l.txt")
    try:
        with open(l, "w", encoding="utf-8") as f:
            for p in files:
                safe_p = p.replace("'", "'\\''")
                f.write(f"file '{safe_p}'\n")
        ffmpeg_path = resolve_ffmpeg_path()
        subprocess.run([ffmpeg_path, "-f", "concat", "-safe", "0", "-i", l, "-c", "copy", "-y", out], 
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        os.remove(l)
        return True
    except: return False

def handle_alert(driver):
    try: 
        driver.switch_to.alert.accept()
        time.sleep(1)
        return True
    except Exception as e:
        rethrow_if_window_closed(e)
        return False

def rethrow_if_window_closed(err):
    if isinstance(err, NoSuchWindowException):
        raise

def switch_voice_core(driver, voice_name):
    """
    精简版：回归原版成功逻辑 + 修复弹窗等待问题
    """
    wait = WebDriverWait(driver, 5)
    clean = voice_name.replace(".MP3","").replace(".mp3","").replace(".WAV","").strip()
    
    try:
        print(f"[流程] 开始切换到音色: {clean}")
        
        # --- 步骤1: 点击"声音克隆"切换模式 ---
        print("[流程] 点击'声音克隆'按钮...")
        try:
            # 优先通过 ID 定位（最可靠）
            clone_tab = wait.until(EC.element_to_be_clickable((By.ID, "clone")))
            print("[成功] 通过 ID 找到按钮")
        except Exception as e:
            rethrow_if_window_closed(e)
            # 备选：XPath
            clone_tab = wait.until(EC.element_to_be_clickable((By.XPATH, 
                "//button[contains(text(),'声音克隆')] | "
                "//div[contains(text(),'声音克隆')] | "
                "//span[text()='声音克隆']/parent::*"
            )))
            print("[成功] 通过 XPath 找到按钮")
        
        # 滚动到视口并点击
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", clone_tab)
        time.sleep(0.5)
        
        try:
            clone_tab.click()
            print("[成功] 原生点击成功")
        except Exception as e:
            rethrow_if_window_closed(e)
            driver.execute_script("arguments[0].click();", clone_tab)
            print("[成功] JS 点击成功")
        
        # 等待页面切换 - 不要等标题，而是等特征元素
        print("[流程] 等待页面切换...")
        try:
            # 等待文本框或"更换声音"按钮出现
            wait.until(EC.presence_of_element_located((By.XPATH, 
                "//textarea | //button[contains(text(),'更换声音')]"
            )))
            print("[成功] 页面已切换")
            time.sleep(1.5)  # 给页面加载时间
        except Exception as e:
            rethrow_if_window_closed(e)
            print("[警告] 未检测到页面切换，强制等待")
            time.sleep(3)

        # --- 步骤2: 点击"更换声音"打开音色列表 ---
        print("[流程] 点击'更换声音'按钮...")
        try:
            change_btn = wait.until(EC.element_to_be_clickable((By.XPATH, 
                "//button[contains(text(),'更换声音')] | "
                "//div[contains(text(),'更换声音')]"
            )))
            
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", change_btn)
            time.sleep(0.3)
            
            try:
                change_btn.click()
            except Exception as e:
                rethrow_if_window_closed(e)
                driver.execute_script("arguments[0].click();", change_btn)
            
            print("[成功] 更换声音按钮已点击")
            
            # 🟢 关键修复：等待弹窗内容加载（确保弹窗可见且列表已渲染）
            try:
                def dialog_ready(drv):
                    try:
                        return drv.execute_script("""
                            const dialog = document.querySelector('#choose_voice_modal[open], dialog[open].modal');
                            if (!dialog) return false;
                            const scroll = dialog.querySelector('.tab-content.overflow-y-auto');
                            if (!scroll) return false;
                            const useBtn = dialog.querySelector('button:contains("使用"), button');
                            return !!useBtn;
                        """)
                    except:
                        return False

                wait.until(dialog_ready)
                print("[成功] 音色列表已加载")
                time.sleep(0.8)  # 给渲染时间
            except Exception as e:
                rethrow_if_window_closed(e)
                print("[警告] 未检测到音色列表，强制等待")
                time.sleep(2)
                
        except Exception as e:
            rethrow_if_window_closed(e)
            print(f"[警告] 点击更换声音失败（可能列表已显示）: {e}")
            time.sleep(1.5)

        # 如果弹窗还没出现，再尝试点击一次
        try:
            driver.find_element(By.XPATH, "//div[@role='dialog']")
        except:
            try:
                change_btn = driver.find_element(By.XPATH, 
                    "//button[contains(text(),'更换声音')] | //div[contains(text(),'更换声音')]"
                )
                driver.execute_script("arguments[0].click();", change_btn)
                time.sleep(0.8)
            except:
                pass

        # --- 步骤3: 滚动查找音色（复刻原版成功逻辑）---
        print(f"[流程] 开始搜索音色: {clean}")
        
        # 使用 JS 查找，处理名称被省略为 ...
        found_target = None
        
        # 🟢 滚动逻辑：复刻原版的简单有效策略
        for i in range(15):
            try:
                tar = driver.execute_script("""
                    const clean = arguments[0];
                    const norm = (s) => String(s || '')
                        .replace(/[\\s]+/g, '')
                        .replace(/[.·•。！!，,、:：…]/g, '')
                        .toLowerCase();
                    const stripEllipsis = (s) => String(s || '').replace(/(\\.\\.\\.|…)+$/, '');
                    const target = norm(clean);
                    const dialog = document.querySelector('#choose_voice_modal[open], dialog[open].modal');
                    const scope = dialog || document;
                    const cards = Array.from(scope.querySelectorAll('div')).filter(d =>
                        d.querySelector('button') && d.querySelector('h3')
                    );
                    for (const card of cards) {
                        const h3 = card.querySelector('h3');
                        if (!h3) continue;
                        const raw = stripEllipsis(h3.textContent);
                        const name = norm(raw);
                        if (!name) continue;
                        if (
                            name.startsWith(target) ||
                            target.startsWith(name) ||
                            target.includes(name) ||
                            name.includes(target)
                        ) {
                            const btn = Array.from(card.querySelectorAll('button'))
                                .find(b => b.textContent && b.textContent.includes('使用'));
                            if (btn) return btn;
                        }
                    }
                    return null;
                """, clean)
                if tar:
                    found_target = tar
                    print(f"[成功] 第 {i+1} 次尝试找到音色")
                    break
            except Exception as e:
                rethrow_if_window_closed(e)
                pass
            
            # 🟢 只滚动弹窗内的可滚动容器，避免滚动外层页面
            try:
                scroll_box = driver.execute_script("""
                    const dialog = document.querySelector('#choose_voice_modal[open], dialog[open].modal');
                    if (!dialog) return null;
                    const scroll = dialog.querySelector('.tab-content.overflow-y-auto');
                    if (scroll) return scroll;
                    return dialog;
                """)

                if not scroll_box:
                    raise Exception("no scroll box")

                before = driver.execute_script(
                    "return {top: arguments[0].scrollTop, h: arguments[0].scrollHeight, c: arguments[0].clientHeight};",
                    scroll_box,
                )
                driver.execute_script("arguments[0].scrollTop = arguments[0].scrollTop + 500;", scroll_box)
                after = driver.execute_script(
                    "return {top: arguments[0].scrollTop, h: arguments[0].scrollHeight, c: arguments[0].clientHeight};",
                    scroll_box,
                )

                if after and before and after.get("top") == before.get("top"):
                    driver.execute_script(
                        "arguments[0].dispatchEvent(new WheelEvent('wheel', {deltaY: 600, bubbles: true}));",
                        scroll_box,
                    )
                    print(f"[滚动] 第 {i+1} 次 - 弹窗内滚轮")
                else:
                    print(f"[滚动] 第 {i+1} 次 - 弹窗内滚动")
            except Exception as e:
                rethrow_if_window_closed(e)
                print(f"[滚动] 第 {i+1} 次 - 弹窗滚动失败")
            
            time.sleep(0.6)

        # --- 步骤4: 点击找到的音色 ---
        if found_target:
            # 滚动到中心
            driver.execute_script(
                "arguments[0].scrollIntoView({behavior:'auto', block:'center'});", 
                found_target
            )
            time.sleep(0.5)
            
            # 点击
            try:
                found_target.click()
                print("[成功] 原生点击音色")
            except Exception as e:
                rethrow_if_window_closed(e)
                driver.execute_script("arguments[0].click();", found_target)
                print("[成功] JS 点击音色")
            
            print(f"[成功] 已选中音色: {clean}")
            # 关闭弹窗，避免遮挡输入框
            try:
                driver.execute_script("""
                    var dialog = document.querySelector('div[role="dialog"]');
                    if (dialog) {
                        var closeBtn = dialog.querySelector('button[aria-label*="关闭"], .el-dialog__headerbtn, .el-dialog__close');
                        if (closeBtn) closeBtn.click();
                    }
                """)
            except:
                pass
            try:
                driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
            except:
                pass
            time.sleep(0.5)
            time.sleep(2)
            return True
        else:
            print(f"[失败] 遍历 15 次未找到音色: {clean}")
            # 调试：打印当前可见的音色
            try:
                visible_voices = driver.execute_script("""
                    var buttons = Array.from(document.querySelectorAll('button'));
                    var useButtons = buttons.filter(b => b.textContent.includes('使用'));
                    var voices = useButtons.map(b => {
                        var parent = b.closest('div');
                        return parent ? parent.textContent.substring(0, 50) : '';
                    });
                    return voices.slice(0, 10);
                """)
                print(f"[调试] 当前可见的前10个音色: {visible_voices}")
            except Exception as e:
                rethrow_if_window_closed(e)
                pass
            return False

    except Exception as e:
        rethrow_if_window_closed(e)
        print(f"[异常] switch_voice_core 总体错误: {e}")
        import traceback
        traceback.print_exc()
        
        # 处理可能的弹窗
        try:
            driver.switch_to.alert.accept()
            time.sleep(0.5)
        except:
            pass
        
        return False

# 🟢 修复后的 generate_audio_core 方法
def download_audio(url, fp):
    try:
        urllib.request.urlretrieve(url, fp)
        return True
    except Exception as e:
        print(f"[警告] 默认下载失败，尝试跳过证书校验: {e}")
        try:
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(url, context=ctx) as resp, open(fp, "wb") as out_f:
                out_f.write(resp.read())
            return True
        except Exception as e2:
            print(f"[错误] 下载重试失败: {e2}")
            return False

def normalize_filename_fragment(value):
    if value is None:
        return ""
    cleaned = str(value).strip()
    if not cleaned:
        return ""
    cleaned = cleaned.replace("/", "_").replace("\\", "_").replace(":", "_")
    cleaned = cleaned.replace("\n", "").replace("\r", "").replace("\t", "")
    return cleaned[:64]

def generate_audio_core(driver, text, out_dir, tid, batch_name, seq=None):
    """
    使用队列机制的配音生成逻辑
    """
    chunks = split_text(text)
    is_single = len(chunks) == 1
    clean_name = text[:10].replace("\n", "").replace("/", "").strip()
    seq_name = normalize_filename_fragment(seq)
    final_name = f"{seq_name}.mp3" if seq_name else f"{tid:02d}_{clean_name}.mp3"
    files = []
    tmp = os.path.join(out_dir, "temp")
    if not os.path.exists(tmp): 
        os.makedirs(tmp)
    
    print(f"\n{'='*60}")
    print(f"[任务开始] ID: {tid}, 分块数: {len(chunks)}")
    print(f"{'='*60}")
    
    for j, c in enumerate(chunks):
        print(f"\n--- 分块 {j+1}/{len(chunks)} ---")
        print(f"文本: {c[:50]}...")
        
        handle_alert(driver)
        
        # 🟢 关键步骤1: 清空队列
        driver.execute_script("window.clearAudioQueue();")
        print("[准备] 已清空音频队列")
        
        # 输入文本
        try:
            box = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.XPATH, "//textarea"))
            )
            driver.execute_script(
                "arguments[0].scrollIntoView({block:'center'});", box
            )

            # 只用 JS 写入并触发事件，避免点击被遮挡
            driver.execute_script(
                "arguments[0].focus();"
                "arguments[0].value = arguments[1];"
                "arguments[0].dispatchEvent(new Event('input', {bubbles:true}));"
                "arguments[0].dispatchEvent(new Event('change', {bubbles:true}));",
                box, c
            )
            print("[输入] 文本已填充")
            
        except (ElementNotInteractableException, ElementClickInterceptedException) as e:
            print(f"[警告] 输入框不可交互，尝试重连: {e}")
            try:
                driver = init_driver_for_tasks()
                box = WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.XPATH, "//textarea"))
                )
                driver.execute_script(
                    "arguments[0].scrollIntoView({block:'center'});", box
                )
                driver.execute_script(
                    "arguments[0].focus();"
                    "arguments[0].value = arguments[1];"
                    "arguments[0].dispatchEvent(new Event('input', {bubbles:true}));"
                    "arguments[0].dispatchEvent(new Event('change', {bubbles:true}));",
                    box, c
                )
                print("[输入] 文本已填充（重连后）")
            except Exception as e2:
                rethrow_if_window_closed(e2)
                print(f"[错误] 输入文本失败（重连后）: {e2}")
                return False
        except Exception as e:
            rethrow_if_window_closed(e)
            print(f"[错误] 输入文本失败: {e}")
            return False
        
        # 点击生成按钮
        try:
            gen = driver.find_element(By.XPATH, "//button[contains(text(),'生成配音')]")
            
            # 检查按钮是否禁用
            is_disabled = driver.execute_script(
                "return arguments[0].disabled || arguments[0].classList.contains('disabled');", 
                gen
            )
            
            if is_disabled:
                print("[警告] 按钮被禁用，尝试激活...")
                box.click()
                box.send_keys(" ")
                time.sleep(0.5)
            
            # 点击生成
            driver.execute_script("arguments[0].click();", gen)
            print("[点击] 生成按钮已点击")
            
            click_time = time.time()
            
        except Exception as e:
            rethrow_if_window_closed(e)
            print(f"[错误] 点击生成按钮失败: {e}")
            return False
        
        # 🟢 关键步骤2: 轮询等待队列中出现结果
        url = None
        task_sn = None
        print("[等待] 开始轮询队列...")
        
        for wait_count in range(120):  # 最多等2分钟
            time.sleep(1)
            
            # 每5秒打印一次进度
            if wait_count % 5 == 0 and wait_count > 0:
                elapsed = time.time() - click_time
                print(f"  ⏱ 已等待 {int(elapsed)} 秒...")
            
            # 🟢 从队列中获取最新结果
            result = driver.execute_script("return window.getLatestAudio();")
            
            if result:
                print(f"[检测] 第 {wait_count+1} 秒检测到结果")
                print(f"[数据] 完整结果: {result}")
                
                # 提取 URL
                if isinstance(result, dict):
                    url = result.get('audioUrl')
                    task_sn = result.get('taskSn')
                    
                    if url:
                        print(f"[成功] 提取到 URL: {url[:80]}...")
                        if task_sn:
                            print(f"[信息] 任务SN: {task_sn}")
                        break
                    else:
                        print(f"[警告] 结果中没有 audioUrl 字段")
                        print(f"[调试] 可用字段: {list(result.keys())}")
        
        # 超时处理
        if not url:
            elapsed = time.time() - click_time
            print(f"[失败] 超时！等待了 {int(elapsed)} 秒未获取到结果")
            
            # 🟢 尝试直接查询 API（备用方案）
            print("[尝试] 直接从页面查找音频元素...")
            try:
                # 查找页面上的 audio 标签或包含 mp3 的链接
                audio_urls = driver.execute_script("""
                    var urls = [];
                    
                    // 方法1: 查找 audio 元素
                    document.querySelectorAll('audio').forEach(function(el) {
                        if (el.src) urls.push(el.src);
                    });
                    
                    // 方法2: 查找所有包含 .mp3 的 src 属性
                    document.querySelectorAll('[src*=".mp3"]').forEach(function(el) {
                        urls.push(el.src);
                    });
                    
                    // 方法3: 查找所有链接
                    document.querySelectorAll('a[href*=".mp3"]').forEach(function(el) {
                        urls.push(el.href);
                    });
                    
                    return urls;
                """)
                
                if audio_urls:
                    url = audio_urls[-1]  # 取最后一个（最新的）
                    print(f"[发现] 从页面提取到 URL: {url[:80]}...")
                else:
                    print("[失败] 页面上也没有找到音频")
                    
            except Exception as e:
                rethrow_if_window_closed(e)
                print(f"[错误] 页面查找失败: {e}")
            
            if not url:
                handle_alert(driver)
                continue  # 跳过这个分块
        
        # 🟢 单条：直接使用网络请求的音频链接
        if url and is_single:
            state.completed_files[str(tid)] = url
            state.completed_meta[str(tid)] = {"url": url, "name": final_name}
            print(f"[完成] 单条任务直接使用链接: {url[:80]}...")
            return True

        # 🟢 下载音频
        if url:
            fp = os.path.join(tmp, f"{tid}_p{j}.mp3")
            try:
                print(f"[下载] 开始下载...")
                if not download_audio(url, fp):
                    raise Exception("download failed")
                
                # 验证文件
                if os.path.exists(fp):
                    size = os.path.getsize(fp)
                    if size > 0:
                        print(f"[成功] 下载完成，文件大小: {size} 字节")
                        files.append(fp)
                    else:
                        print(f"[错误] 文件大小为0")
                        os.remove(fp)
                else:
                    print(f"[错误] 文件未生成")
                    
            except Exception as e:
                print(f"[错误] 下载失败: {e}")
                import traceback
                traceback.print_exc()
        
        # 间隔时间
        time.sleep(1.5)
    
    # 🟢 文件处理
    print(f"\n{'='*60}")
    print(f"[汇总] 成功生成 {len(files)}/{len(chunks)} 个分块")
    print(f"{'='*60}\n")
    
    if not files:
        print("[失败] 没有生成任何音频文件")
        return False
    
    dest = os.path.join(out_dir, final_name)
    
    try:
        if len(files) == 1:
            # 单文件直接移动
            if os.path.exists(dest):
                os.remove(dest)
            shutil.move(files[0], dest)
            state.completed_files[str(tid)] = f"/files/{batch_name}/{final_name}"
            state.completed_meta[str(tid)] = {"url": state.completed_files[str(tid)], "name": final_name}
            print(f"[完成] 已保存: {dest}")
            return True
        else:
            # 多文件合并
            print(f"[合并] 使用 FFmpeg 合并 {len(files)} 个文件...")
            if merge_audio(files, dest):
                state.completed_files[str(tid)] = f"/files/{batch_name}/{final_name}"
                state.completed_meta[str(tid)] = {"url": state.completed_files[str(tid)], "name": final_name}
                print(f"[完成] 合并成功: {dest}")
                # 清理临时文件
                for f in files:
                    try:
                        os.remove(f)
                    except:
                        pass
                return True
            else:
                print(f"[警告] FFmpeg 合并失败，保留分块文件")
                # 将分块文件移动到输出目录
                for f in files:
                    try:
                        shutil.move(f, out_dir)
                    except:
                        pass
                return True
                
    except Exception as e:
        print(f"[错误] 文件处理失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def get_driver():
    if state.driver:
        try: 
            state.driver.title
            return state.driver
        except:
            try:
                state.driver.quit()
            except:
                pass
            state.driver = None
    
    for lock in ["SingletonLock", "SingletonCookie"]:
        try: shutil.rmtree(os.path.join(PROFILE_DIR, lock), ignore_errors=True)
        except: pass

    opts = Options()
    chrome_bin = resolve_chrome_binary()
    if chrome_bin:
        opts.binary_location = chrome_bin
    opts.add_argument(f"--user-data-dir={PROFILE_DIR}")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--remote-debugging-port=0")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])

    chromedriver_path = resolve_chromedriver_path()
    if chromedriver_path:
        service = Service(chromedriver_path)
    else:
        service = Service(ChromeDriverManager().install())
    state.driver = webdriver.Chrome(service=service, options=opts)
    return state.driver

def is_driver_alive(driver):
    try:
        _ = driver.current_url
        _ = driver.window_handles
        return True
    except Exception:
        return False

def init_driver_for_tasks():
    """
    Ensure driver is alive and ready for task execution; reopen if browser was closed.
    """
    if state.driver and is_driver_alive(state.driver):
        return state.driver
    for _ in range(2):
        driver = get_driver()
        try:
            driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": JS_API_SNIFFER})
            driver.get("https://nicevoice.org/")
            driver.refresh()
            try: WebDriverWait(driver, 20).until(EC.element_to_be_clickable((By.ID, "clone"))).click()
            except: pass
            # 确保文本框可交互
            try:
                WebDriverWait(driver, 15).until(EC.element_to_be_clickable((By.XPATH, "//textarea")))
            except:
                pass
            time.sleep(2)
            return driver
        except Exception as e:
            print(f"[警告] Driver 初始化失败，尝试重启: {e}")
            try:
                driver.quit()
            except:
                pass
            state.driver = None
            time.sleep(1)
    raise Exception("Driver 初始化失败")

class TaskItem(BaseModel):
    id: int
    text: str
    voice: str
    seq: Optional[str] = None
    status: str = "等待"

class TaskRequest(BaseModel):
    tasks: List[TaskItem]

class DownloadSelectedRequest(BaseModel):
    ids: List[int]
@app.get("/api/status")
def get_status():
    return {
        "log": state.current_log, 
        "running": state.is_running, 
        "progress": state.progress,
        "files": state.completed_files,
        "statuses": state.task_statuses,
        "batch_download": state.batch_download
    }

@app.post("/api/download_selected")
def download_selected(req: DownloadSelectedRequest):
    if not req.ids:
        return {"error": "No ids"}
    selected = [str(i) for i in req.ids]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_name = f"Selected_{ts}.zip"
    zip_path = os.path.join(SAVE_DIR, zip_name)
    tmp_dir = os.path.join(SAVE_DIR, f"_selected_tmp_{ts}")
    os.makedirs(tmp_dir, exist_ok=True)

    zipped_files = 0
    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for tid in selected:
                url = state.completed_files.get(tid)
                meta = state.completed_meta.get(tid, {})
                name = meta.get("name") or f"{tid}.mp3"

                if not url:
                    continue

                if url.startswith("/files/"):
                    rel = url.split("?", 1)[0].replace("/files/", "", 1)
                    local_path = os.path.join(SAVE_DIR, rel)
                    if os.path.exists(local_path):
                        zf.write(local_path, name)
                        zipped_files += 1
                    continue

                if url.startswith("http"):
                    local_path = os.path.join(tmp_dir, name)
                    if download_audio(url, local_path):
                        zf.write(local_path, name)
                        zipped_files += 1
    finally:
        try:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except:
            pass

    if zipped_files > 0 and os.path.exists(zip_path):
        return {"url": f"/files/{zip_name}?t={int(time.time())}"}
    return {"error": "No files to zip"}


@app.post("/api/login")
def login():
    try:
        driver = get_driver()
        driver.get("https://nicevoice.org/")
        state.current_log = "请在浏览器登录"
        return {"msg": "OK"}
    except Exception as e: return {"error": str(e)}

@app.get("/api/voices")
def fetch_voices():
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r', encoding='utf-8') as f:
                state.voices = json.load(f)
            if state.voices: return {"voices": state.voices, "source": "cache"}
        except: pass

    try:
        state.current_log = "正在抓取..."
        driver = get_driver()
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": JS_API_SNIFFER})
        driver.get("https://nicevoice.org/")
        try: WebDriverWait(driver, 20).until(EC.element_to_be_clickable((By.ID, "clone"))).click()
        except: pass

        found_data = None
        for _ in range(20):
            time.sleep(0.5)
            res = driver.execute_script("return window._MY_VOICE_DATA;")
            if res: found_data = res; break
        
        if found_data:
            names = set()
            def extract(d):
                if isinstance(d, dict):
                    if "referenceName" in d: names.add(d["referenceName"])
                    for v in d.values(): extract(v)
                elif isinstance(d, list):
                    for i in d: extract(i)
            extract(found_data)
            state.voices = sorted([n for n in names if n])
            with open(CACHE_FILE, 'w', encoding='utf-8') as f: json.dump(state.voices, f)
            state.current_log = f"获取到 {len(state.voices)} 个音色"
            return {"voices": state.voices}
        else: return {"voices": [], "error": "未获取到数据"}
    except Exception as e: return {"error": str(e)}

def run_tasks_thread(tasks: List[TaskItem]):
    state.is_running = True
    state.progress = 0
    state.completed_files = {} 
    state.task_statuses = {} 
    state.batch_download = ""
    state.completed_meta = {}
    
    total = len(tasks)
    batch_name = f"Batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    state.batch_name = batch_name
    out_dir = os.path.join(SAVE_DIR, batch_name)
    if not os.path.exists(out_dir): os.makedirs(out_dir)
    
    driver = init_driver_for_tasks()
    
    last_voice = None
    for i, task in enumerate(tasks):
        tid = str(task.id)
        state.task_statuses[tid] = "⏳ 准备中"
        state.current_log = f"处理 {task.id}/{total}..."
        task_done = False
        for attempt in range(2):
            try:
                if task.voice != last_voice:
                    state.current_log = f"切换音色: {task.voice}"
                    if switch_voice_core(driver, task.voice): 
                        last_voice = task.voice
                    else: 
                        state.current_log = f"❌ 切人失败"
                        state.task_statuses[tid] = "❌ 音色误"
                        time.sleep(1)
                        # 切换失败则跳过生成，避免误用上一个音色
                        state.progress = int(((i + 1) / total) * 100)
                        continue
                else:
                    state.current_log = f"音色未变，跳过切换: {task.voice}"

                state.current_log = f"生成第 {task.id} 条..."
                state.task_statuses[tid] = "⏳ 生成中..."
                
                if generate_audio_core(driver, task.text, out_dir, task.id, batch_name, task.seq):
                     state.current_log = f"✅ 完成"
                     state.task_statuses[tid] = "✅ 完成"
                else: 
                     state.current_log = f"❌ 失败"
                     if state.task_statuses[tid] != "❌ 音色误": 
                         state.task_statuses[tid] = "❌ 生成失败"
                task_done = True
                break
            except NoSuchWindowException:
                print("[警告] 浏览器窗口已关闭，尝试重连...")
                state.current_log = "浏览器关闭，正在重连..."
                try:
                    driver = init_driver_for_tasks()
                except Exception as e:
                    print(f"[错误] 重连失败: {e}")
                last_voice = None
                time.sleep(1)

        if not task_done:
            state.current_log = f"❌ 失败"
            if state.task_statuses[tid] != "❌ 音色误":
                state.task_statuses[tid] = "❌ 生成失败"
        
        state.progress = int(((i + 1) / total) * 100)
        time.sleep(1)

    state.is_running = False
    # 补全单条任务的本地文件，方便打包
    for tid, meta in state.completed_meta.items():
        try:
            url = meta.get("url", "")
            name = meta.get("name", "")
            if not url or not name:
                continue
            if url.startswith("http"):
                local_path = os.path.join(out_dir, name)
                if not os.path.exists(local_path):
                    print(f"[打包] 下载单条任务音频: {tid}")
                    if download_audio(url, local_path):
                        state.completed_files[str(tid)] = f"/files/{batch_name}/{name}"
        except Exception as e:
            print(f"[打包] 下载单条失败: {e}")

    # 打包批量下载（跳过临时目录）
    zip_path = os.path.join(SAVE_DIR, f"{batch_name}.zip")
    zipped_files = 0
    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, dirs, files in os.walk(out_dir):
                if os.path.basename(root) == "temp":
                    continue
                for name in files:
                    full_path = os.path.join(root, name)
                    rel_path = os.path.relpath(full_path, out_dir)
                    zf.write(full_path, rel_path)
                    zipped_files += 1
    except:
        zipped_files = 0

    if zipped_files > 0 and os.path.exists(zip_path):
        state.batch_download = f"/files/{batch_name}.zip?t={int(time.time())}"
        state.current_log = "全部完成（可下载全部）"
    else:
        state.current_log = "全部完成"

    # 任务结束后关闭浏览器
    try:
        if state.driver:
            state.driver.quit()
            state.driver = None
    except:
        state.driver = None

@app.post("/api/run")
def run_tasks(req: TaskRequest):
    if state.is_running: return {"error": "Running"}
    t = threading.Thread(target=run_tasks_thread, args=(req.tasks,))
    t.start()
    return {"msg": "Started"}

@app.get("/")
def serve_index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

if __name__ == "__main__":
    import uvicorn
    print("🚀 服务启动！请访问 http://127.0.0.1:8000")
    if os.environ.get("NICEVOICE_NO_BROWSER", "").lower() not in ("1", "true", "yes"):
        def _open_browser():
            time.sleep(1.5)
            try:
                webbrowser.open("http://127.0.0.1:8000")
            except:
                pass
        threading.Thread(target=_open_browser, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8000)
