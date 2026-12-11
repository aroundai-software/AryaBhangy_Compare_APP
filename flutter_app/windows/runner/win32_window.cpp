#include "win32_window.h"

#include <dwmapi.h>
#include <flutter_windows.h>

#include "resource.h"

namespace {

/// Window attribute that enables dark mode window decorations.
///
/// Redefined in case the developer's machine has a Windows SDK older than
/// version 10.0.22000.0.
/// See: https://docs.microsoft.com/windows/win32/api/dwmapi/ne-dwmapi-dwmwindowattribute
#ifndef DWMWA_USE_IMMERSIVE_DARK_MODE
#define DWMWA_USE_IMMERSIVE_DARK_MODE 20
#endif

#ifndef DWMWA_WINDOW_CORNER_PREFERENCE
#define DWMWA_WINDOW_CORNER_PREFERENCE 33
#endif

#ifndef DWMWCP_ROUND
#define DWMWCP_ROUND 2
#endif

constexpr const wchar_t kWindowClassName[] = L"FLUTTER_RUNNER_WIN32_WINDOW";

/// Registry key for app theme preference.
///
/// A value of 0 indicates apps should use dark mode. A non-zero or missing
/// value indicates apps should use light mode.
constexpr const wchar_t kGetPreferredBrightnessRegKey[] =
  L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize";
constexpr const wchar_t kGetPreferredBrightnessRegValue[] = L"AppsUseLightTheme";

// Fallback when the monitor size cannot be read.
constexpr int kMinWindowWidth = 960;
constexpr int kMinWindowHeight = 540;

void WindowMinSize(HWND hwnd, LONG* width, LONG* height) {
  *width = kMinWindowWidth;
  *height = kMinWindowHeight;
  HMONITOR monitor = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST);
  MONITORINFO info;
  info.cbSize = sizeof(MONITORINFO);
  if (monitor != nullptr && GetMonitorInfo(monitor, &info)) {
    *width = (info.rcMonitor.right - info.rcMonitor.left) / 2;
    *height = (info.rcMonitor.bottom - info.rcMonitor.top) / 2;
  }
}

// The number of Win32Window objects that currently exist.
static int g_active_window_count = 0;

using EnableNonClientDpiScaling = BOOL __stdcall(HWND hwnd);

// Scale helper to convert logical scaler values to physical using passed in
// scale factor
int Scale(int source, double scale_factor) {
  return static_cast<int>(source * scale_factor);
}

// Dynamically loads the |EnableNonClientDpiScaling| from the User32 module.
// This API is only needed for PerMonitor V1 awareness mode.
void EnableFullDpiSupportIfAvailable(HWND hwnd) {
  HMODULE user32_module = LoadLibraryA("User32.dll");
  if (!user32_module) {
    return;
  }
  auto enable_non_client_dpi_scaling =
      reinterpret_cast<EnableNonClientDpiScaling*>(
          GetProcAddress(user32_module, "EnableNonClientDpiScaling"));
  if (enable_non_client_dpi_scaling != nullptr) {
    enable_non_client_dpi_scaling(hwnd);
  }
  FreeLibrary(user32_module);
}

void RoundWindowCorners(HWND hwnd) {
  if (IsZoomed(hwnd)) {
    SetWindowRgn(hwnd, nullptr, TRUE);
    return;
  }
  RECT rect;
  GetWindowRect(hwnd, &rect);
  const int width = rect.right - rect.left;
  const int height = rect.bottom - rect.top;
  UINT dpi = 96;
  HMODULE user32 = GetModuleHandleA("User32.dll");
  if (user32) {
    using GetDpiForWindowFn = UINT(WINAPI*)(HWND);
    auto get_dpi = reinterpret_cast<GetDpiForWindowFn>(
        GetProcAddress(user32, "GetDpiForWindow"));
    if (get_dpi) {
      dpi = get_dpi(hwnd);
    }
  }
  const int radius = MulDiv(16, static_cast<int>(dpi), 96);
  HRGN region = CreateRoundRectRgn(0, 0, width + 1, height + 1, radius, radius);
  SetWindowRgn(hwnd, region, TRUE);
}

}  // namespace

// Manages the Win32Window's window class registration.
class WindowClassRegistrar {
 public:
  ~WindowClassRegistrar() = default;

  // Returns the singleton registrar instance.
  static WindowClassRegistrar* GetInstance() {
    if (!instance_) {
      instance_ = new WindowClassRegistrar();
    }
    return instance_;
  }

  // Returns the name of the window class, registering the class if it hasn't
  // previously been registered.
  const wchar_t* GetWindowClass();

  // Unregisters the window class. Should only be called if there are no
  // instances of the window.
  void UnregisterWindowClass();

 private:
  WindowClassRegistrar() = default;

  static WindowClassRegistrar* instance_;

  bool class_registered_ = false;
};

WindowClassRegistrar* WindowClassRegistrar::instance_ = nullptr;

const wchar_t* WindowClassRegistrar::GetWindowClass() {
  if (!class_registered_) {
    WNDCLASS window_class{};
    window_class.hCursor = LoadCursor(nullptr, IDC_ARROW);
    window_class.lpszClassName = kWindowClassName;
    // No CS_HREDRAW / CS_VREDRAW: repainting the whole window on every
    // resize step fills it with the background brush over the Flutter view.
    window_class.style = 0;
    window_class.cbClsExtra = 0;
    window_class.cbWndExtra = 0;
    window_class.hInstance = GetModuleHandle(nullptr);
    window_class.hIcon =
        LoadIcon(window_class.hInstance, MAKEINTRESOURCE(IDI_APP_ICON));
    // Same pale page color as the Flutter background, so a resize that has
    // not reached the Flutter view yet does not flash black.
    static HBRUSH background = CreateSolidBrush(RGB(0xF5, 0xF7, 0xF6));
    window_class.hbrBackground = background;
    window_class.lpszMenuName = nullptr;
    window_class.lpfnWndProc = Win32Window::WndProc;
    RegisterClass(&window_class);
    class_registered_ = true;
  }
  return kWindowClassName;
}

void WindowClassRegistrar::UnregisterWindowClass() {
  UnregisterClass(kWindowClassName, nullptr);
  class_registered_ = false;
}

Win32Window::Win32Window() {
  ++g_active_window_count;
}

Win32Window::~Win32Window() {
  --g_active_window_count;
  Destroy();
}

bool Win32Window::Create(const std::wstring& title,
                         const Point& origin,
                         const Size& size) {
  Destroy();

  const wchar_t* window_class =
      WindowClassRegistrar::GetInstance()->GetWindowClass();

  const POINT target_point = {static_cast<LONG>(origin.x),
                              static_cast<LONG>(origin.y)};
  HMONITOR monitor = MonitorFromPoint(target_point, MONITOR_DEFAULTTONEAREST);
  UINT dpi = FlutterDesktopGetDpiForMonitor(monitor);
  double scale_factor = dpi / 96.0;

  HWND window = CreateWindow(
      window_class, title.c_str(), WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN,
      Scale(origin.x, scale_factor), Scale(origin.y, scale_factor),
      Scale(size.width, scale_factor), Scale(size.height, scale_factor),
      nullptr, nullptr, GetModuleHandle(nullptr), this);

  if (!window) {
    return false;
  }

  UpdateTheme(window);

  const bool created = OnCreate();
  // Ask Windows to measure the frame again so the black caption is gone
  // on the first open, not only after a later resize.
  SetWindowPos(window, nullptr, 0, 0, 0, 0,
               SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER |
                   SWP_NOACTIVATE);
  RoundWindowCorners(window);
  return created;
}

bool Win32Window::Show() {
  return ShowWindow(window_handle_, SW_SHOWNORMAL);
}

// static
LRESULT CALLBACK Win32Window::WndProc(HWND const window,
                                      UINT const message,
                                      WPARAM const wparam,
                                      LPARAM const lparam) noexcept {
  if (message == WM_NCCREATE) {
    auto window_struct = reinterpret_cast<CREATESTRUCT*>(lparam);
    SetWindowLongPtr(window, GWLP_USERDATA,
                     reinterpret_cast<LONG_PTR>(window_struct->lpCreateParams));

    auto that = static_cast<Win32Window*>(window_struct->lpCreateParams);
    EnableFullDpiSupportIfAvailable(window);
    that->window_handle_ = window;
  } else if (Win32Window* that = GetThisFromHandle(window)) {
    return that->MessageHandler(window, message, wparam, lparam);
  }

  return DefWindowProc(window, message, wparam, lparam);
}

LRESULT
Win32Window::MessageHandler(HWND hwnd,
                            UINT const message,
                            WPARAM const wparam,
                            LPARAM const lparam) noexcept {
  switch (message) {
    case WM_DESTROY:
      window_handle_ = nullptr;
      Destroy();
      if (quit_on_close_) {
        PostQuitMessage(0);
      }
      return 0;

    case WM_DPICHANGED: {
      auto newRectSize = reinterpret_cast<RECT*>(lparam);
      LONG newWidth = newRectSize->right - newRectSize->left;
      LONG newHeight = newRectSize->bottom - newRectSize->top;

      SetWindowPos(hwnd, nullptr, newRectSize->left, newRectSize->top, newWidth,
                   newHeight, SWP_NOZORDER | SWP_NOACTIVATE);

      return 0;
    }
    case WM_ENTERSIZEMOVE:
      in_size_loop_ = true;
      // The rounded region is the old size. Drop it so the border can follow
      // the cursor; the corners come back when the drag ends.
      SetWindowRgn(hwnd, nullptr, FALSE);
      return 0;

    case WM_EXITSIZEMOVE:
      in_size_loop_ = false;
      RoundWindowCorners(hwnd);
      return 0;

    case WM_GETMINMAXINFO: {
      auto* info = reinterpret_cast<MINMAXINFO*>(lparam);
      LONG min_w = 0;
      LONG min_h = 0;
      WindowMinSize(hwnd, &min_w, &min_h);
      info->ptMinTrackSize.x = min_w;
      info->ptMinTrackSize.y = min_h;
      return 0;
    }

    case WM_SIZE: {
      // A minimized window's client area is the iconic 160x28 size. Resizing
      // the Flutter view to that lays the whole UI out, and restoring lays it
      // out again. Leave the view at its real size until the window is open.
      if (wparam == SIZE_MINIMIZED) {
        return 0;
      }
      if (wparam != SIZE_MAXIMIZED && !IsZoomed(hwnd)) {
        RECT window;
        GetWindowRect(hwnd, &window);
        LONG min_w = 0;
        LONG min_h = 0;
        WindowMinSize(hwnd, &min_w, &min_h);
        const int width = window.right - window.left;
        const int height = window.bottom - window.top;
        if (width < min_w || height < min_h) {
          SetWindowPos(hwnd, nullptr, window.left, window.top,
                       width < min_w ? min_w : width,
                       height < min_h ? min_h : height,
                       SWP_NOZORDER | SWP_NOACTIVATE);
          return 0;
        }
      }
      if (!in_size_loop_) {
        RoundWindowCorners(hwnd);
      }
      FitChildToClient();
      return 0;
    }

    case WM_ACTIVATE:
      if (child_content_ != nullptr) {
        SetFocus(child_content_);
      }
      return 0;

    case WM_NCCALCSIZE:
      if (wparam == TRUE) {
        // The green header is the title bar. Keep the client area full-bleed
        // so there is no second black caption above it.
        auto* params = reinterpret_cast<NCCALCSIZE_PARAMS*>(lparam);
        if (IsZoomed(hwnd)) {
          HMONITOR monitor = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST);
          MONITORINFO info;
          info.cbSize = sizeof(MONITORINFO);
          if (GetMonitorInfo(monitor, &info)) {
            params->rgrc[0] = info.rcWork;
          }
        }
        return 0;
      }
      break;

    case WM_NCHITTEST: {
      if (IsZoomed(hwnd)) {
        return HTCLIENT;
      }
      POINT pt = {static_cast<LONG>(static_cast<short>(LOWORD(lparam))),
                  static_cast<LONG>(static_cast<short>(HIWORD(lparam)))};
      ScreenToClient(hwnd, &pt);
      RECT rc;
      GetClientRect(hwnd, &rc);
      const int border = ResizeBorder();
      const bool left = pt.x < border;
      const bool right = pt.x >= rc.right - border;
      const bool top = pt.y < border;
      const bool bottom = pt.y >= rc.bottom - border;
      if (top && left) {
        return HTTOPLEFT;
      }
      if (top && right) {
        return HTTOPRIGHT;
      }
      if (bottom && left) {
        return HTBOTTOMLEFT;
      }
      if (bottom && right) {
        return HTBOTTOMRIGHT;
      }
      if (left) {
        return HTLEFT;
      }
      if (right) {
        return HTRIGHT;
      }
      if (top) {
        return HTTOP;
      }
      if (bottom) {
        return HTBOTTOM;
      }
      return HTCLIENT;
    }

    case WM_DWMCOLORIZATIONCOLORCHANGED:
      UpdateTheme(hwnd);
      return 0;
  }

  return DefWindowProc(window_handle_, message, wparam, lparam);
}

void Win32Window::Destroy() {
  UnsubclassChild();
  OnDestroy();

  if (window_handle_) {
    DestroyWindow(window_handle_);
    window_handle_ = nullptr;
  }
  if (g_active_window_count == 0) {
    WindowClassRegistrar::GetInstance()->UnregisterWindowClass();
  }
}

Win32Window* Win32Window::GetThisFromHandle(HWND const window) noexcept {
  return reinterpret_cast<Win32Window*>(
      GetWindowLongPtr(window, GWLP_USERDATA));
}

void Win32Window::FitChildToClient() {
  if (child_content_ == nullptr || window_handle_ == nullptr) {
    return;
  }
  RECT rect = GetClientArea();
  const int width = rect.right - rect.left;
  const int height = rect.bottom - rect.top;
  if (width <= 0 || height <= 0) {
    return;
  }
  RECT child;
  GetWindowRect(child_content_, &child);
  POINT origin = {0, 0};
  ClientToScreen(window_handle_, &origin);
  const int child_width = child.right - child.left;
  const int child_height = child.bottom - child.top;
  if (child.left == origin.x && child.top == origin.y &&
      child_width == width && child_height == height) {
    return;
  }
  MoveWindow(child_content_, rect.left, rect.top, width, height, TRUE);
}

int Win32Window::ResizeBorder() const {
  const UINT dpi = window_handle_ == nullptr ? 96 : GetDpiForWindow(window_handle_);
  return MulDiv(8, dpi, 96);
}

LRESULT CALLBACK Win32Window::ChildResizeProc(HWND hwnd,
                                               UINT message,
                                               WPARAM wparam,
                                               LPARAM lparam) noexcept {
  auto* self = reinterpret_cast<Win32Window*>(GetPropW(hwnd, L"FlutterFrame"));
  if (self != nullptr && message == WM_NCHITTEST &&
      self->window_handle_ != nullptr && !IsZoomed(self->window_handle_)) {
    POINT pt = {static_cast<LONG>(static_cast<short>(LOWORD(lparam))),
                static_cast<LONG>(static_cast<short>(HIWORD(lparam)))};
    ScreenToClient(self->window_handle_, &pt);
    RECT rc;
    GetClientRect(self->window_handle_, &rc);
    const int border = self->ResizeBorder();
    const bool on_edge = pt.x < border || pt.y < border ||
                         pt.x >= rc.right - border || pt.y >= rc.bottom - border;
    if (on_edge) {
      return HTTRANSPARENT;
    }
  }
  if (self != nullptr && self->child_proc_ != nullptr) {
    return CallWindowProc(self->child_proc_, hwnd, message, wparam, lparam);
  }
  return DefWindowProc(hwnd, message, wparam, lparam);
}

void Win32Window::UnsubclassChild() {
  if (child_content_ == nullptr || child_proc_ == nullptr) {
    return;
  }
  SetWindowLongPtr(child_content_, GWLP_WNDPROC,
                   reinterpret_cast<LONG_PTR>(child_proc_));
  RemovePropW(child_content_, L"FlutterFrame");
  child_proc_ = nullptr;
}

void Win32Window::SetChildContent(HWND content) {
  UnsubclassChild();
  child_content_ = content;
  SetParent(content, window_handle_);
  SetPropW(content, L"FlutterFrame", this);
  child_proc_ = reinterpret_cast<WNDPROC>(SetWindowLongPtr(
      content, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(ChildResizeProc)));
  FitChildToClient();
  SetFocus(child_content_);
}

RECT Win32Window::GetClientArea() {
  RECT frame;
  GetClientRect(window_handle_, &frame);
  return frame;
}

HWND Win32Window::GetHandle() {
  return window_handle_;
}

void Win32Window::SetQuitOnClose(bool quit_on_close) {
  quit_on_close_ = quit_on_close;
}

bool Win32Window::OnCreate() {
  // No-op; provided for subclasses.
  return true;
}

void Win32Window::OnDestroy() {
  // No-op; provided for subclasses.
}

void Win32Window::UpdateTheme(HWND const window) {
  DWORD light_mode;
  DWORD light_mode_size = sizeof(light_mode);
  LSTATUS result = RegGetValue(HKEY_CURRENT_USER, kGetPreferredBrightnessRegKey,
                               kGetPreferredBrightnessRegValue,
                               RRF_RT_REG_DWORD, nullptr, &light_mode,
                               &light_mode_size);

  if (result == ERROR_SUCCESS) {
    BOOL enable_dark_mode = light_mode == 0;
    DwmSetWindowAttribute(window, DWMWA_USE_IMMERSIVE_DARK_MODE,
                          &enable_dark_mode, sizeof(enable_dark_mode));
  }
  const DWORD corner_preference = DWMWCP_ROUND;
  DwmSetWindowAttribute(window, DWMWA_WINDOW_CORNER_PREFERENCE,
                        &corner_preference, sizeof(corner_preference));
}
