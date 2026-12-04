#!/usr/bin/env python3
"""Aplica la marca Kadum al árbol del cliente antes de compilar.

Uso:  python3 kadum/apply.py <soporte|tecnico>

Se corre una sola vez sobre un checkout limpio (en CI, justo después de
checkout). Cada reemplazo exige encontrar el texto original exactamente: si
upstream cambia, el script falla en vez de dejar un binario a medio marcar.

Este fork se distribuye bajo AGPL-3.0, igual que el proyecto original.
"""
import json
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
KADUM = ROOT / "kadum"
MARKER = KADUM / ".applied"


def fail(msg):
    sys.exit(f"kadum/apply.py: {msg}")


def sub(rel, old, new, count=1):
    """Reemplaza `old` por `new` en `rel`; exige exactamente `count` apariciones."""
    path = ROOT / rel
    # newline="" conserva los fines de línea del checkout (CRLF en Windows).
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    if "\r\n" in text:
        old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
    found = text.count(old)
    if found != count:
        fail(f"{rel}: se esperaban {count} apariciones de {old[:70]!r} y hay {found}")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text.replace(old, new))


def rust_str(s):
    return json.dumps(s, ensure_ascii=False)


def load_variant(name):
    common = json.loads((KADUM / "variants" / "common.json").read_text(encoding="utf-8"))
    var = json.loads((KADUM / "variants" / f"{name}.json").read_text(encoding="utf-8"))
    cfg = dict(common)
    cfg.update({k: v for k, v in var.items() if not k.endswith("-settings")})
    for key in ("override-settings", "default-settings", "hard-settings"):
        cfg[key] = {**common.get(key, {}), **var.get(key, {})}
    return cfg


def patch_core(cfg):
    # Servidor, llave y nombre interno. El nombre sin espacios evita romper los
    # comandos del registro de Windows y define la carpeta de configuración.
    rc = "libs/hbb_common/src/config.rs"
    sub(rc, 'RwLock::new("RustDesk".to_owned());', f'RwLock::new({rust_str(cfg["app_name"])}.to_owned());')
    sub(rc, 'pub const RENDEZVOUS_SERVERS: &[&str] = &["rs-ny.rustdesk.com"];',
        f'pub const RENDEZVOUS_SERVERS: &[&str] = &[{rust_str(cfg["rendezvous_server"])}];')
    sub(rc, 'pub const RS_PUB_KEY: &str = "OeVuKk5nlHiXp+APNn0Y3pC1Iwpwn44JGqrQCsWqmBw=";',
        f'pub const RS_PUB_KEY: &str = {rust_str(cfg["server_key"])};')

    # Configuración fija de Kadum: se aplica con el mismo mecanismo que un
    # cliente personalizado (mapas override/default/hard), pero desde el binario.
    payload = {
        "override-settings": cfg["override-settings"],
        "default-settings": cfg["default-settings"],
        **cfg["hard-settings"],
    }
    embedded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    if '"#' in embedded:
        fail("la configuración no puede contener la secuencia \"#")
    cm = "src/common.rs"
    sub(cm, "pub fn load_custom_client() {\n",
        "pub fn load_custom_client() {\n    kadum_apply_builtin_config();\n")
    sub(cm, "pub fn read_custom_client(config: &str) {\n",
        "pub fn read_custom_client(config: &str) {\n    kadum_apply_builtin_config();\n")
    # Separa la parte que aplica los datos para reutilizarla sin firma de RustDesk.
    sub(cm,
        '        log::error!("Failed to parse custom client config");\n'
        '        return;\n'
        '    };\n'
        '\n'
        '    if let Some(app_name) = data.remove("app-name") {\n',
        '        log::error!("Failed to parse custom client config");\n'
        '        return;\n'
        '    };\n'
        '    apply_custom_client_data(data);\n'
        '}\n'
        '\n'
        '// Kadum: configuración fija compilada en el binario (ver kadum/variants).\n'
        f'const KADUM_CLIENT_CONFIG: &str = r#"{embedded}"#;\n'
        '\n'
        'pub fn kadum_apply_builtin_config() {\n'
        '    static ONCE: std::sync::Once = std::sync::Once::new();\n'
        '    ONCE.call_once(|| {\n'
        '        match serde_json::from_str::<HashMap<String, serde_json::Value>>(KADUM_CLIENT_CONFIG) {\n'
        '            Ok(data) => apply_custom_client_data(data),\n'
        '            Err(e) => log::error!("Kadum: configuración inválida: {e}"),\n'
        '        }\n'
        '    });\n'
        '}\n'
        '\n'
        'fn apply_custom_client_data(mut data: HashMap<String, serde_json::Value>) {\n'
        '    if let Some(app_name) = data.remove("app-name") {\n')

    # En Windows el nombre del .exe podía fijar servidor, llave y API
    # ("...-host=x,key=y.exe") por encima de todo. Una copia renombrada mandaría
    # la contraseña del técnico a otro servidor, así que se apaga.
    sub("src/platform/windows.rs",
        "pub fn get_license_from_exe_name() -> ResultType<CustomServer> {\n",
        "pub fn get_license_from_exe_name() -> ResultType<CustomServer> {\n"
        '    if true {\n'
        '        bail!("Kadum: la configuración por nombre de archivo está deshabilitada");\n'
        '    }\n')


def patch_windows(cfg):
    # Los metadatos de Windows van en ASCII (sin acentos) por compatibilidad.
    name = cfg["display_name"].replace("é", "e")
    desc = cfg["description"].replace("é", "e")
    exe = cfg["app_name"].lower() + ".exe"
    copyright_ = f"Copyright © 2026 {cfg['company']}. Basado en RustDesk (AGPL-3.0)."
    old_copy = 'LegalCopyright = "Copyright © 2026 Purslane Tech Pte. Ltd. All rights reserved."'
    for toml in ("Cargo.toml", "libs/portable/Cargo.toml"):
        sub(toml, old_copy, f'LegalCopyright = "{copyright_}"')
        sub(toml, 'ProductName = "RustDesk"', f'ProductName = "{name}"')
        sub(toml, 'OriginalFilename = "rustdesk.exe"', f'OriginalFilename = "{exe}"')
        sub(toml, 'FileDescription = "RustDesk Remote Desktop"', f'FileDescription = "{desc}"')
    sub("Cargo.toml", 'description = "RustDesk Remote Desktop"', f'description = "{desc}"')
    sub("libs/portable/Cargo.toml", 'description = "RustDesk Remote Desktop"', f'description = "{desc}"')
    sub("Cargo.toml", 'name = "RustDesk"\nidentifier = "com.carriez.rustdesk"',
        f'name = "{name}"\nidentifier = "{cfg["android_id"]}"')
    sub("libs/portable/src/main.rs", 'const APP_PREFIX: &str = "rustdesk";',
        f'const APP_PREFIX: &str = "{cfg["app_name"].lower()}";')

    rc = "flutter/windows/runner/Runner.rc"
    sub(rc, 'VALUE "CompanyName", "Purslane Tech Pte. Ltd." "\\0"', f'VALUE "CompanyName", "{cfg["company"]}" "\\0"')
    sub(rc, 'VALUE "FileDescription", "RustDesk Remote Desktop" "\\0"', f'VALUE "FileDescription", "{desc}" "\\0"')
    sub(rc, 'VALUE "InternalName", "rustdesk" "\\0"', f'VALUE "InternalName", "{cfg["app_name"].lower()}" "\\0"')
    sub(rc, 'VALUE "LegalCopyright", "Copyright © 2026 Purslane Tech Pte. Ltd. All rights reserved." "\\0"',
        f'VALUE "LegalCopyright", "{copyright_}" "\\0"')
    sub(rc, 'VALUE "OriginalFilename", "rustdesk.exe" "\\0"', f'VALUE "OriginalFilename", "{exe}" "\\0"')
    sub(rc, 'VALUE "ProductName", "RustDesk" "\\0"', f'VALUE "ProductName", "{name}" "\\0"')
    sub("flutter/windows/runner/main.cpp", 'std::wstring app_name = L"RustDesk";',
        f'std::wstring app_name = L"{cfg["app_name"]}";')


def patch_android(cfg):
    a = "flutter/android/app"
    sub(f"{a}/build.gradle", 'applicationId "com.carriez.flutter_hbb"', f'applicationId "{cfg["android_id"]}"')
    man = f"{a}/src/main/AndroidManifest.xml"
    sub(man, 'android:label="RustDesk"', f'android:label="{cfg["display_name"]}"')
    sub(man, 'android:label="RustDesk Input"', f'android:label="{cfg["display_name"]} - entrada"')
    sub(man, '<data android:scheme="rustdesk" />', f'<data android:scheme="{cfg["app_name"].lower()}" />')
    st = f"{a}/src/main/res/values/strings.xml"
    sub(st, '<string name="app_name">RustDesk</string>', f'<string name="app_name">{cfg["display_name"]}</string>')
    sub(st, "when RustDesk screen sharing", f"when {cfg['display_name']} screen sharing")
    sub(st, "Keeps the RustDesk remote desktop host", f"Keeps the {cfg['display_name']} remote desktop host")
    kt = f"{a}/src/main/kotlin/com/carriez/flutter_hbb"
    sub(f"{kt}/MainService.kt", 'const val DEFAULT_NOTIFY_TITLE = "RustDesk"',
        f'const val DEFAULT_NOTIFY_TITLE = "{cfg["display_name"]}"')
    sub(f"{kt}/MainService.kt", 'val channelName = "RustDesk Service"', f'val channelName = "{cfg["display_name"]}"')
    sub(f"{kt}/MainService.kt", 'description = "RustDesk Service Channel"',
        f'description = "{cfg["display_name"]}"')
    sub(f"{kt}/BootReceiver.kt", '"RustDesk is Open"', f'"{cfg["display_name"]}"')
    bg = f"{a}/src/main/res/values/ic_launcher_background.xml"
    sub(bg, '<color name="ic_launcher_background">#ffffff</color>',
        '<color name="ic_launcher_background">#0B0D10</color>')


def patch_about(cfg):
    web, privacy, source = cfg["website"], cfg["privacy_url"], cfg["source_url"]
    host = web.split("://", 1)[1]
    credit = (f"{cfg['display_name']} © 2026 {cfg['company']}.\\n"
              "Basado en RustDesk © Purslane Tech Pte. Ltd., software libre bajo la licencia "
              "AGPL-3.0, sin garantía.\\n"
              f"Código fuente: {source}")

    d = "flutter/lib/desktop/pages/desktop_setting_page.dart"
    sub(d, "launchUrlString('https://rustdesk.com/privacy.html');", f"launchUrlString('{privacy}');")
    sub(d, "launchUrlString('https://rustdesk.com');", f"launchUrlString('{web}');")
    sub(d, "'Copyright © ${DateTime.now().toString().substring(0, 4)} Purslane Tech Pte. Ltd.\\n$license',",
        f"'{credit}\\n$license',")
    sub(d, "translate('Slogan_tip'),", "'AGPL-3.0',")
    sub(d, "decoration: const BoxDecoration(color: Color(0xFF2c8cff)),",
        "decoration: const BoxDecoration(color: Color(0xFF0B0D10)),")

    m = "flutter/lib/mobile/pages/settings_page.dart"
    sub(m, "const url = 'https://rustdesk.com/';", f"const url = '{web}';", count=2)
    sub(m, "child: Text('rustdesk.com',", f"child: Text('{host}',", count=2)
    sub(m, "launchUrlString('https://rustdesk.com/privacy.html'),\n"
           "              leading: Icon(Icons.privacy_tip),\n"
           "            )\n",
        f"launchUrlString('{privacy}'),\n"
        "              leading: Icon(Icons.privacy_tip),\n"
        "            ),\n"
        "            SettingsTile(\n"
        "              title: Text('Basado en RustDesk (AGPL-3.0)'),\n"
        "              value: Padding(\n"
        "                padding: EdgeInsets.symmetric(vertical: 8),\n"
        f"                child: Text('{credit}'),\n"
        "              ),\n"
        f"              onPressed: (context) => launchUrlString('{source}'),\n"
        "              leading: Icon(Icons.code),\n"
        "            )\n")

    sub("flutter/lib/common.dart", "launchUrl(Uri.parse('https://rustdesk.com'));", f"launchUrl(Uri.parse('{web}'));")
    sub("flutter/lib/mobile/pages/connection_page.dart", "'https://rustdesk.com/download'", f"'{web}'")
    sub("flutter/lib/desktop/pages/desktop_home_page.dart", "Uri.parse('https://rustdesk.com/download')", f"Uri.parse('{web}')")
    sub("flutter/lib/desktop/pages/connection_page.dart", '"https://rustdesk.com/pricing"', f'"{web}"')
    ip = "flutter/lib/desktop/pages/install_page.dart"
    sub(ip, "'https://rustdesk.com/privacy.html'", f"'{privacy}'", count=2)


def copy_icons():
    a = KADUM / "assets"
    for f in (a / "res").iterdir():
        if f.name == "app_icon.ico":
            continue
        shutil.copyfile(f, ROOT / "res" / f.name)
    shutil.copyfile(a / "res" / "app_icon.ico", ROOT / "flutter/windows/runner/resources/app_icon.ico")
    shutil.copyfile(a / "flutter" / "icon.svg", ROOT / "flutter/assets/icon.svg")
    shutil.copyfile(a / "flutter" / "icon.png", ROOT / "flutter/assets/icon.png")
    res = ROOT / "flutter/android/app/src/main/res"
    for d in (a / "android").iterdir():
        for f in d.iterdir():
            target = res / d.name / f.name
            if not target.exists():
                fail(f"no existe {target.relative_to(ROOT)}")
            shutil.copyfile(f, target)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("soporte", "tecnico"):
        fail("uso: python3 kadum/apply.py <soporte|tecnico>")
    if MARKER.exists():
        fail(f"ya se aplicó ({MARKER.read_text().strip()}); usa un checkout limpio")
    cfg = load_variant(sys.argv[1])
    patch_core(cfg)
    patch_windows(cfg)
    patch_android(cfg)
    patch_about(cfg)
    copy_icons()
    MARKER.write_text(sys.argv[1] + "\n")
    print(f"Marca {cfg['display_name']} aplicada ({cfg['app_name']}, {cfg['android_id']}).")


if __name__ == "__main__":
    main()
