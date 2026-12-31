/* Minimal Win32 helper compiled with Neutron's winegcc.
 *
 * Runs inside the same Wine prefix / wineserver as Adobe Premiere Pro.exe so the
 * native Linux FX.palette companion can invoke Premiere's Win32-only operations:
 *   - Label / Label group (.kys keystroke via SendInput)
 *   - Add Tracks... dialog shortcut + fill + Enter
 *   - Native Paste Attributes (OleSetClipboard PProAE/Exchange/TrackItem XML + shortcut)
 *   - Optional GDI BitBlt window capture for verifying dialog checkboxes on Wine
 */

#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <ole2.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

typedef struct {
    HWND best;
    DWORD pid;
    int best_area;
} FindCtx;

static BOOL CALLBACK find_premiere_cb(HWND hwnd, LPARAM lparam) {
    FindCtx *ctx = (FindCtx *)lparam;
    char cls[128] = {0};
    char title[512] = {0};
    RECT r;
    int w, h, area;

    if (!IsWindowVisible(hwnd)) return TRUE;
    GetClassNameA(hwnd, cls, sizeof(cls));
    GetWindowTextA(hwnd, title, sizeof(title));
    if (strcmp(cls, "Premiere Pro") != 0 && strstr(title, "Adobe Premiere") == NULL) {
        return TRUE;
    }
    if (!GetWindowRect(hwnd, &r)) return TRUE;
    w = r.right - r.left;
    h = r.bottom - r.top;
    area = (w > 0 && h > 0) ? (w * h) : 0;
    if (area > ctx->best_area || ctx->best == NULL) {
        ctx->best = hwnd;
        ctx->best_area = area;
        GetWindowThreadProcessId(hwnd, &ctx->pid);
    }
    return TRUE;
}

static HWND find_premiere(DWORD *out_pid) {
    FindCtx ctx = {0};
    EnumWindows(find_premiere_cb, (LPARAM)&ctx);
    if (out_pid) *out_pid = ctx.pid;
    return ctx.best;
}

static void pump_messages(void) {
    MSG msg;
    while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
}

static void sleep_pumping(int ms) {
    DWORD end = GetTickCount() + (DWORD)ms;
    while ((int)(end - GetTickCount()) > 0) {
        pump_messages();
        Sleep(15);
    }
}

static int focus_hwnd(HWND hwnd) {
    if (!hwnd) return 0;
    if (IsIconic(hwnd)) ShowWindow(hwnd, SW_RESTORE);
    BringWindowToTop(hwnd);
    SetForegroundWindow(hwnd);
    SetActiveWindow(hwnd);
    for (int i = 0; i < 20; i++) {
        pump_messages();
        if (GetForegroundWindow() == hwnd) return 1;
        Sleep(25);
    }
    DWORD fg_pid = 0, target_pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &fg_pid);
    GetWindowThreadProcessId(hwnd, &target_pid);
    return (fg_pid != 0 && fg_pid == target_pid);
}

static int is_extended_vk(WORD vk) {
    switch (vk) {
        case VK_INSERT: case VK_DELETE: case VK_HOME: case VK_END:
        case VK_PRIOR: case VK_NEXT:
        case VK_LEFT: case VK_RIGHT: case VK_UP: case VK_DOWN:
        case VK_RCONTROL: case VK_RMENU: case VK_DIVIDE: case VK_NUMLOCK:
            return 1;
        default:
            return 0;
    }
}

static int send_key_combo(WORD vk, int ctrl, int alt, int shift) {
    INPUT inputs[16];
    int n = 0;
    WORD mods[3];
    int nmods = 0;
    DWORD ext = is_extended_vk(vk) ? KEYEVENTF_EXTENDEDKEY : 0;

    ZeroMemory(inputs, sizeof(inputs));
    if (ctrl) mods[nmods++] = VK_CONTROL;
    if (alt)  mods[nmods++] = VK_MENU;
    if (shift) mods[nmods++] = VK_SHIFT;

    for (int i = 0; i < nmods; i++) {
        inputs[n].type = INPUT_KEYBOARD;
        inputs[n].ki.wVk = mods[i];
        inputs[n].ki.wScan = (WORD)MapVirtualKeyW(mods[i], MAPVK_VK_TO_VSC);
        n++;
    }
    inputs[n].type = INPUT_KEYBOARD;
    inputs[n].ki.wVk = vk;
    inputs[n].ki.wScan = (WORD)MapVirtualKeyW(vk, MAPVK_VK_TO_VSC);
    inputs[n].ki.dwFlags = ext;
    n++;

    inputs[n].type = INPUT_KEYBOARD;
    inputs[n].ki.wVk = vk;
    inputs[n].ki.wScan = (WORD)MapVirtualKeyW(vk, MAPVK_VK_TO_VSC);
    inputs[n].ki.dwFlags = ext | KEYEVENTF_KEYUP;
    n++;

    for (int i = nmods - 1; i >= 0; i--) {
        inputs[n].type = INPUT_KEYBOARD;
        inputs[n].ki.wVk = mods[i];
        inputs[n].ki.wScan = (WORD)MapVirtualKeyW(mods[i], MAPVK_VK_TO_VSC);
        inputs[n].ki.dwFlags = KEYEVENTF_KEYUP;
        n++;
    }

    UINT sent = SendInput((UINT)n, inputs, sizeof(INPUT));
    return sent == (UINT)n;
}

typedef struct {
    DWORD pid;
    HWND main_hwnd;
    HWND found;
} DialogCtx;

static BOOL CALLBACK find_dialog_cb(HWND hwnd, LPARAM lparam) {
    DialogCtx *ctx = (DialogCtx *)lparam;
    DWORD pid = 0;
    RECT r;
    if (hwnd == ctx->main_hwnd || !IsWindowVisible(hwnd)) return TRUE;
    GetWindowThreadProcessId(hwnd, &pid);
    if (pid != ctx->pid) return TRUE;
    if (!GetWindowRect(hwnd, &r)) return TRUE;
    int w = r.right - r.left;
    int h = r.bottom - r.top;
    if (w >= 140 && h >= 100) {
        char cls[128] = {0};
        char title[256] = {0};
        GetClassNameA(hwnd, cls, sizeof(cls));
        GetWindowTextA(hwnd, title, sizeof(title));
        if (title[0] != '\0' || strcmp(cls, "#32770") == 0) {
            ctx->found = hwnd;
            return FALSE;
        }
    }
    return TRUE;
}

static HWND wait_for_dialog(DWORD pid, HWND main_hwnd, int timeout_ms) {
    int elapsed = 0;
    while (elapsed < timeout_ms) {
        pump_messages();
        DialogCtx ctx = { pid, main_hwnd, NULL };
        EnumWindows(find_dialog_cb, (LPARAM)&ctx);
        if (ctx.found) return ctx.found;
        Sleep(30);
        elapsed += 30;
    }
    return NULL;
}

static int save_window_bmp(HWND hwnd, const char *out_path) {
    RECT r;
    if (!GetWindowRect(hwnd, &r)) return 0;
    int w = r.right - r.left;
    int h = r.bottom - r.top;
    if (w <= 0 || h <= 0) return 0;

    HDC hdc_win = GetDC(hwnd);
    HDC hdc_mem = CreateCompatibleDC(hdc_win);
    HBITMAP hbm = CreateCompatibleBitmap(hdc_win, w, h);
    HGDIOBJ old = SelectObject(hdc_mem, hbm);
    BitBlt(hdc_mem, 0, 0, w, h, hdc_win, 0, 0, SRCCOPY);
    SelectObject(hdc_mem, old);

    BITMAPINFOHEADER bi;
    ZeroMemory(&bi, sizeof(bi));
    bi.biSize = sizeof(bi);
    bi.biWidth = w;
    bi.biHeight = h;
    bi.biPlanes = 1;
    bi.biBitCount = 24;
    bi.biCompression = BI_RGB;

    DWORD stride = ((w * 3 + 3) & ~3);
    DWORD img_size = stride * (DWORD)h;
    unsigned char *pixels = (unsigned char *)calloc(1, img_size);
    if (!pixels) {
        DeleteObject(hbm);
        DeleteDC(hdc_mem);
        ReleaseDC(hwnd, hdc_win);
        return 0;
    }
    GetDIBits(hdc_mem, hbm, 0, (UINT)h, pixels, (BITMAPINFO *)&bi, DIB_RGB_COLORS);

    BITMAPFILEHEADER fh;
    ZeroMemory(&fh, sizeof(fh));
    fh.bfType = 0x4D42;
    fh.bfOffBits = sizeof(fh) + sizeof(bi);
    fh.bfSize = fh.bfOffBits + img_size;

    FILE *f = fopen(out_path, "wb");
    if (!f) {
        free(pixels);
        DeleteObject(hbm);
        DeleteDC(hdc_mem);
        ReleaseDC(hwnd, hdc_win);
        return 0;
    }
    fwrite(&fh, sizeof(fh), 1, f);
    fwrite(&bi, sizeof(bi), 1, f);
    fwrite(pixels, img_size, 1, f);
    fclose(f);

    free(pixels);
    DeleteObject(hbm);
    DeleteDC(hdc_mem);
    ReleaseDC(hwnd, hdc_win);
    return 1;
}

static unsigned char *read_entire_file(const char *path, size_t *out_len) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    if (sz < 0) { fclose(f); return NULL; }
    fseek(f, 0, SEEK_SET);
    unsigned char *buf = (unsigned char *)malloc((size_t)sz);
    if (!buf) { fclose(f); return NULL; }
    size_t n = fread(buf, 1, (size_t)sz, f);
    fclose(f);
    if (out_len) *out_len = n;
    return buf;
}

/* ---- Minimal COM IDataObject for OleSetClipboard ---- */

static unsigned char *g_clip_buf = NULL;
static size_t g_clip_len = 0;
static UINT g_clip_fmt = 0;
static int g_clip_reads = 0;
static int g_clip_enums = 0;
static int g_clip_queries = 0;

typedef struct {
    IEnumFORMATETC iface;
    LONG ref;
    ULONG pos;
} EnumFmt;

static HRESULT STDMETHODCALLTYPE ef_qi(IEnumFORMATETC *This, REFIID riid, void **ppv) {
    if (IsEqualIID(riid, &IID_IUnknown) || IsEqualIID(riid, &IID_IEnumFORMATETC)) {
        *ppv = This;
        IEnumFORMATETC_AddRef(This);
        return S_OK;
    }
    *ppv = NULL;
    return E_NOINTERFACE;
}
static ULONG STDMETHODCALLTYPE ef_addref(IEnumFORMATETC *This) {
    return (ULONG)InterlockedIncrement(&((EnumFmt *)This)->ref);
}
static ULONG STDMETHODCALLTYPE ef_release(IEnumFORMATETC *This) {
    LONG r = InterlockedDecrement(&((EnumFmt *)This)->ref);
    if (r == 0) free(This);
    return (ULONG)r;
}
static HRESULT STDMETHODCALLTYPE ef_next(IEnumFORMATETC *This, ULONG celt, FORMATETC *rgelt, ULONG *fetched) {
    EnumFmt *e = (EnumFmt *)This;
    if (!rgelt) return E_INVALIDARG;
    if (celt > 0 && e->pos == 0) {
        rgelt[0].cfFormat = (CLIPFORMAT)g_clip_fmt;
        rgelt[0].ptd = NULL;
        rgelt[0].dwAspect = DVASPECT_CONTENT;
        rgelt[0].lindex = -1;
        rgelt[0].tymed = TYMED_HGLOBAL;
        e->pos = 1;
        if (fetched) *fetched = 1;
        return (celt == 1) ? S_OK : S_FALSE;
    }
    if (fetched) *fetched = 0;
    return S_FALSE;
}
static HRESULT STDMETHODCALLTYPE ef_skip(IEnumFORMATETC *This, ULONG celt) {
    ((EnumFmt *)This)->pos += celt;
    return (((EnumFmt *)This)->pos <= 1) ? S_OK : S_FALSE;
}
static HRESULT STDMETHODCALLTYPE ef_reset(IEnumFORMATETC *This) {
    ((EnumFmt *)This)->pos = 0;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE ef_clone(IEnumFORMATETC *This, IEnumFORMATETC **pp) {
    (void)This; *pp = NULL; return E_NOTIMPL;
}
static IEnumFORMATETCVtbl g_ef_vtbl = { ef_qi, ef_addref, ef_release, ef_next, ef_skip, ef_reset, ef_clone };

typedef struct {
    IDataObject iface;
    LONG ref;
} DataObj;

static HRESULT STDMETHODCALLTYPE do_qi(IDataObject *This, REFIID riid, void **ppv) {
    if (IsEqualIID(riid, &IID_IUnknown) || IsEqualIID(riid, &IID_IDataObject)) {
        *ppv = This;
        IDataObject_AddRef(This);
        return S_OK;
    }
    *ppv = NULL;
    return E_NOINTERFACE;
}
static ULONG STDMETHODCALLTYPE do_addref(IDataObject *This) {
    return (ULONG)InterlockedIncrement(&((DataObj *)This)->ref);
}
static ULONG STDMETHODCALLTYPE do_release(IDataObject *This) {
    LONG r = InterlockedDecrement(&((DataObj *)This)->ref);
    if (r == 0) free(This);
    return (ULONG)r;
}
static HRESULT STDMETHODCALLTYPE do_getdata(IDataObject *This, FORMATETC *fmt, STGMEDIUM *med) {
    (void)This;
    if (!fmt || !med) return E_INVALIDARG;
    if (fmt->cfFormat != g_clip_fmt || !(fmt->tymed & TYMED_HGLOBAL)) return DV_E_FORMATETC;
    HGLOBAL h = GlobalAlloc(GMEM_MOVEABLE, g_clip_len);
    if (!h) return E_OUTOFMEMORY;
    void *p = GlobalLock(h);
    memcpy(p, g_clip_buf, g_clip_len);
    GlobalUnlock(h);
    med->tymed = TYMED_HGLOBAL;
    med->hGlobal = h;
    med->pUnkForRelease = NULL;
    g_clip_reads++;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE do_getdatahere(IDataObject *This, FORMATETC *f, STGMEDIUM *m) {
    (void)This; (void)f; (void)m; return E_NOTIMPL;
}
static HRESULT STDMETHODCALLTYPE do_queryget(IDataObject *This, FORMATETC *fmt) {
    (void)This;
    g_clip_queries++;
    if (!fmt) return E_INVALIDARG;
    if (fmt->cfFormat == g_clip_fmt && (fmt->tymed & TYMED_HGLOBAL)) return S_OK;
    return DV_E_FORMATETC;
}
static HRESULT STDMETHODCALLTYPE do_canon(IDataObject *This, FORMATETC *in, FORMATETC *out) {
    (void)This; (void)in; (void)out; return DATA_S_SAMEFORMATETC;
}
static HRESULT STDMETHODCALLTYPE do_setdata(IDataObject *This, FORMATETC *f, STGMEDIUM *m, BOOL rel) {
    (void)This; (void)f; (void)m; (void)rel; return E_NOTIMPL;
}
static HRESULT STDMETHODCALLTYPE do_enum(IDataObject *This, DWORD dir, IEnumFORMATETC **pp) {
    (void)This;
    g_clip_enums++;
    if (dir != DATADIR_GET) return E_NOTIMPL;
    EnumFmt *e = calloc(1, sizeof(EnumFmt));
    e->iface.lpVtbl = &g_ef_vtbl;
    e->ref = 1;
    *pp = &e->iface;
    return S_OK;
}
static HRESULT STDMETHODCALLTYPE do_advise(IDataObject *This, FORMATETC *f, DWORD a, IAdviseSink *s, DWORD *c) {
    (void)This; (void)f; (void)a; (void)s; (void)c; return OLE_E_ADVISENOTSUPPORTED;
}
static HRESULT STDMETHODCALLTYPE do_unadvise(IDataObject *This, DWORD c) {
    (void)This; (void)c; return OLE_E_ADVISENOTSUPPORTED;
}
static HRESULT STDMETHODCALLTYPE do_enumadv(IDataObject *This, IEnumSTATDATA **pp) {
    (void)This; *pp = NULL; return OLE_E_ADVISENOTSUPPORTED;
}
static IDataObjectVtbl g_do_vtbl = {
    do_qi, do_addref, do_release,
    do_getdata, do_getdatahere, do_queryget, do_canon, do_setdata,
    do_enum, do_advise, do_unadvise, do_enumadv
};

static int run_command(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "Usage: fxp_win32_helper <find|key|add-tracks|clip-xml-paste|dialog-shot|serve> ...\n");
        return 2;
    }
    const char *cmd = argv[1];

    if (strcmp(cmd, "find") == 0) {
        DWORD pid = 0;
        HWND hwnd = find_premiere(&pid);
        if (!hwnd) {
            printf("FOUND=0\n");
            return 1;
        }
        char title[512] = {0};
        GetWindowTextA(hwnd, title, sizeof(title));
        printf("FOUND=1 HWND=0x%lx PID=%lu TITLE=%s\n",
               (unsigned long)(ULONG_PTR)hwnd, (unsigned long)pid, title);
        return 0;
    }

    if (strcmp(cmd, "key") == 0 && argc >= 6) {
        WORD vk = (WORD)strtoul(argv[2], NULL, 0);
        int ctrl = atoi(argv[3]);
        int alt = atoi(argv[4]);
        int shift = atoi(argv[5]);
        DWORD pid = 0;
        HWND hwnd = find_premiere(&pid);
        if (!hwnd) {
            fprintf(stderr, "premiere_window_not_found\n");
            return 10;
        }
        int focused = focus_hwnd(hwnd);
        Sleep(60);
        int sent = send_key_combo(vk, ctrl, alt, shift);
        printf("OK=%d FOCUSED=%d HWND=0x%lx\n", sent, focused, (unsigned long)(ULONG_PTR)hwnd);
        return sent ? 0 : 11;
    }

    if (strcmp(cmd, "add-tracks") == 0 && argc >= 8) {
        WORD vk = (WORD)strtoul(argv[2], NULL, 0);
        int ctrl = atoi(argv[3]);
        int alt = atoi(argv[4]);
        int shift = atoi(argv[5]);
        int need_video = atoi(argv[6]);
        int need_audio = atoi(argv[7]);
        DWORD pid = 0;
        HWND hwnd = find_premiere(&pid);
        if (!hwnd) {
            fprintf(stderr, "premiere_window_not_found\n");
            return 10;
        }
        int focused = focus_hwnd(hwnd);
        sleep_pumping(40);
        if (!send_key_combo(vk, ctrl, alt, shift)) {
            printf("OK=0 FOCUSED=%d SENT=0 DLG=0\n", focused);
            return 11;
        }
        HWND dlg = wait_for_dialog(pid, hwnd, 700);
        if (!dlg) {
            /* Focus the Timeline panel (Shift+3) and retry once if another panel held focus. */
            send_key_combo('3', 0, 0, 1);
            sleep_pumping(60);
            send_key_combo(vk, ctrl, alt, shift);
            dlg = wait_for_dialog(pid, hwnd, 2300);
        }
        if (!dlg) {
            printf("OK=0 FOCUSED=%d SENT=1 DLG=0\n", focused);
            return 15;
        }
        focus_hwnd(dlg);
        sleep_pumping(60);
        if (!need_video) { send_key_combo('0', 0, 0, 0); sleep_pumping(30); }
        send_key_combo(VK_TAB, 0, 0, 0); sleep_pumping(30);
        send_key_combo(VK_TAB, 0, 0, 0); sleep_pumping(30);
        if (!need_audio) { send_key_combo('0', 0, 0, 0); sleep_pumping(30); }
        send_key_combo(VK_RETURN, 0, 0, 0);
        /* Wait for the dialog to actually close before returning. */
        for (int i = 0; i < 40; i++) {
            pump_messages();
            if (!IsWindowVisible(dlg)) break;
            Sleep(40);
        }
        printf("OK=1 FOCUSED=%d SENT=1 DLG=0x%lx\n", focused, (unsigned long)(ULONG_PTR)dlg);
        return 0;
    }

    if (strcmp(cmd, "dialog-shot") == 0 && argc >= 4) {
        HWND hwnd = (HWND)(ULONG_PTR)strtoull(argv[2], NULL, 0);
        const char *out_path = argv[3];
        int ok = save_window_bmp(hwnd, out_path);
        printf("OK=%d\n", ok);
        return ok ? 0 : 12;
    }

    if (strcmp(cmd, "clip-xml-paste") == 0 && argc >= 8) {
        const char *fmt_name = argv[2];
        const char *xml_path = argv[3];
        WORD vk = (WORD)strtoul(argv[4], NULL, 0);
        int ctrl = atoi(argv[5]);
        int alt = atoi(argv[6]);
        int shift = atoi(argv[7]);
        int wait_dlg_ms = (argc >= 9) ? atoi(argv[8]) : 2500;
        const char *shot_path = (argc >= 10) ? argv[9] : NULL;
        int auto_enter = (argc >= 11) ? atoi(argv[10]) : 0;

        DWORD pid = 0;
        HWND hwnd = find_premiere(&pid);
        if (!hwnd) {
            fprintf(stderr, "premiere_window_not_found\n");
            return 10;
        }

        g_clip_buf = read_entire_file(xml_path, &g_clip_len);
        if (!g_clip_buf || g_clip_len == 0) {
            if (g_clip_buf) free(g_clip_buf);
            fprintf(stderr, "xml_read_failed\n");
            return 13;
        }

        if (FAILED(OleInitialize(NULL))) {
            free(g_clip_buf);
            fprintf(stderr, "ole_init_failed\n");
            return 14;
        }
        g_clip_fmt = RegisterClipboardFormatA(fmt_name);
        DataObj *d = calloc(1, sizeof(DataObj));
        d->iface.lpVtbl = &g_do_vtbl;
        d->ref = 1;
        HRESULT hr = OleSetClipboard(&d->iface);
        if (FAILED(hr)) {
            IDataObject_Release(&d->iface);
            OleUninitialize();
            free(g_clip_buf);
            fprintf(stderr, "ole_set_clipboard_failed\n");
            return 14;
        }

        int focused = focus_hwnd(hwnd);
        sleep_pumping(15);
        int sent = send_key_combo(vk, ctrl, alt, shift);
        int first_wait = wait_dlg_ms < 350 ? wait_dlg_ms : 350;
        HWND dlg = sent ? wait_for_dialog(pid, hwnd, first_wait) : NULL;
        if (!dlg && sent && wait_dlg_ms > first_wait) {
            /* If another Premiere panel held focus, focus the Timeline (Shift+3) and retry once. */
            send_key_combo('3', 0, 0, 1);
            sleep_pumping(35);
            sent = send_key_combo(vk, ctrl, alt, shift);
            dlg = sent ? wait_for_dialog(pid, hwnd, wait_dlg_ms - first_wait) : NULL;
        }
        if (dlg) {
            RECT r = {0};
            char title[256] = {0};
            GetWindowRect(dlg, &r);
            GetWindowTextA(dlg, title, sizeof(title));
            if (shot_path && shot_path[0]) {
                sleep_pumping(180);
                save_window_bmp(dlg, shot_path);
            }
            printf("CLIP=1 FOCUSED=%d SENT=%d DLG=0x%lx W=%ld H=%ld READS=%d ENUMS=%d QUERIES=%d TITLE=%s\n",
                   focused, sent, (unsigned long)(ULONG_PTR)dlg,
                   (long)(r.right - r.left), (long)(r.bottom - r.top),
                   g_clip_reads, g_clip_enums, g_clip_queries, title);
            if (auto_enter) {
                focus_hwnd(dlg);
                sleep_pumping(25);
                send_key_combo(VK_RETURN, 0, 0, 0);
                sleep_pumping(40);
            }
        } else {
            printf("CLIP=1 FOCUSED=%d SENT=%d DLG=0 READS=%d ENUMS=%d QUERIES=%d\n",
                   focused, sent, g_clip_reads, g_clip_enums, g_clip_queries);
        }

        /* Release clipboard ownership safely while keeping OLE initialized in serve mode. */
        OleSetClipboard(NULL);
        IDataObject_Release(&d->iface);
        free(g_clip_buf);
        g_clip_buf = NULL;
        g_clip_len = 0;
        g_clip_reads = 0;
        g_clip_enums = 0;
        g_clip_queries = 0;
        return (sent && dlg) ? 0 : (sent ? 15 : 11);
    }

    fprintf(stderr, "unknown_command\n");
    return 2;
}

int main(int argc, char **argv) {
    if (argc >= 2 && strcmp(argv[1], "serve") == 0) {
        /* Persistent line-oriented stdin/stdout mode avoids ~400ms Wine startup per action. */
        if (FAILED(OleInitialize(NULL))) {
            fprintf(stderr, "ole_init_failed\n");
            return 14;
        }
        printf("READY\n");
        fflush(stdout);
        char line[4096];
        while (fgets(line, sizeof(line), stdin)) {
            size_t len = strlen(line);
            while (len > 0 && (line[len - 1] == '\n' || line[len - 1] == '\r')) line[--len] = '\0';
            if (len == 0) continue;
            if (strcmp(line, "quit") == 0) break;
            char *args[24];
            int n = 0;
            args[n++] = argv[0];
            char *p = line;
            while (n < 24) {
                args[n++] = p;
                char *tab = strchr(p, '\t');
                if (!tab) break;
                *tab = '\0';
                p = tab + 1;
            }
            if (n >= 2) {
                int rc = run_command(n, args);
                printf("RC=%d\n", rc);
                fflush(stdout);
            }
        }
        OleUninitialize();
        return 0;
    }
    return run_command(argc, argv);
}
