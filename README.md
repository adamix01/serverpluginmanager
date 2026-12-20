# ServerPlugin Manager dla Windows x64

Aplikacja do obsługi serwera Minecraft przez SFTP i API panelu. Wersje programu dostępne są w Releases. Dane połączenia i poświadczenia pozostają w profilu użytkownika.

## Budowanie

Wymagane Go, Python 3.12+, uv i GitHub CLI w archiwum Windows x64. Kroki przygotowania zależności i testów opisuje plik windows.yml. Skrypt build.py przyjmuje katalog zależności i katalog wynikowy. Nie dodawaj do repozytorium plików EXE, katalogu danych użytkownika ani kluczy.

## Wydania

Zmiana app/version.py na wyższy numer na main inicjuje budowę nowego wydania. Publikacja wymaga sekretu Actions SPM_SIGNING_KEY. Zawsze sprawdź zmiany w kodzie i konfiguracji Actions przed ich przyjęciem. Nie udostępniaj dostępu do zapisu niezaufanym osobom. Zachowaj lokalny klucz wydawcy.
