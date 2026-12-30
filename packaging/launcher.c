/* Start only the adjacent private runtime. No PATH lookup or shell. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, LPWSTR args, int show) {
    (void) instance; (void) previous; (void) show;
    static wchar_t folder[32768], exe[32768], line[32768];
    DWORD length = GetModuleFileNameW(NULL, folder, 32768);
    if (!length || length >= 32660) goto failure;
    wchar_t *file = wcsrchr(folder, L'\\');
    if (!file) goto failure;
    *file = 0;
    wcscpy(exe, folder);
    wcscat(exe, L"\\runtime\\pythonw.exe");
    wcscpy(line, L"\"");
    wcscat(line, exe);
    wcscat(line, L"\" -I -B -m ella");
    if (!wcscmp(args, L"--background")) wcscat(line, L" --background");
    STARTUPINFOW si = {0};
    PROCESS_INFORMATION pi = {0};
    si.cb = sizeof(si);
    if (!CreateProcessW(exe, line, NULL, NULL, FALSE, 0, NULL, folder, &si, &pi))
        goto failure;
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
failure:
    MessageBoxW(NULL, L"ELLA could not start. Reinstall the app or extract the full ZIP.",
                L"ELLA", MB_ICONERROR | MB_OK);
    return 1;
}
