/* Windows x64 launcher; delegates to local Python/Tk, never uses a network. */
#define _UNICODE
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command, int show) {
    wchar_t directory[32768], script[32768], args[32768];
    DWORD length = GetModuleFileNameW(NULL, directory, 32768);
    if (!length || length >= 32768) return 1;
    wchar_t *slash = wcsrchr(directory, L'\\');
    if (!slash) return 1;
    *slash = L'\0';
    if (swprintf(script, 32768, L"%ls\\app.py", directory) < 0 ||
        swprintf(args, 32768, L"-3 \"%ls\"", script) < 0) return 1;
    if (GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) {
        MessageBoxW(NULL, L"Keep app.py and the backend beside the launcher.", L"Mailbox Converter", MB_ICONERROR);
        return 1;
    }
    HINSTANCE result = ShellExecuteW(NULL, L"open", L"pyw.exe", args, directory, SW_SHOWNORMAL);
    if ((INT_PTR)result <= 32) {
        MessageBoxW(NULL, L"Install Python 3 for Windows with the Python launcher and Tcl/Tk enabled.", L"Mailbox Converter", MB_ICONERROR);
        return 1;
    }
    return 0;
}
