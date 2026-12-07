// 神魔之塔 版本資訊讀取器
// 用途：遊戲報 checkExist → New Version 時，讀出正確的 version / versionKey
// 用法：H5GG 載入此 JS，或 frida -U -f com.madhead.tos.zh -l tos_read_version.js
// 輸出：console 印出，同時 send() 一份 JSON

function log(s) { console.log("[Version] " + s); }

function readVersionInfo() {
    var names = ["MVersion"];
    var found = [];

    // 遍歷所有 assembly 找 MVersion
    var assemblies = Il2Cpp.domain.assemblies;
    for (var a = 0; a < assemblies.length; a++) {
        var asm = assemblies[a];
        for (var n = 0; n < names.length; n++) {
            var klass = null;
            try { klass = asm.image.class(names[n]); } catch (e) { continue; }
            if (!klass) continue;
            found.push({ asm: asm.name, klass: klass });
        }
    }

    if (found.length === 0) {
        log("找不到 MVersion 類別");
        return null;
    }

    var props = ["DisplayVersion", "VersionKey", "MajorVersion", "CommitId",
                 "VersionTime", "GameAssetKey", "Namespace"];
    var intProps = ["BuildVersion", "RestoreVersion", "TutorialVersion"];
    var floatProps = ["ApplicationVersion"];

    var out = {};
    found.forEach(function (f) {
        log("在 assembly " + f.asm + " 找到 MVersion");
        props.forEach(function (p) {
            try {
                var m = f.klass.method("get_" + p);
                if (!m) return;
                var v = m.invoke();
                out[p] = v;
                log("  " + p + " = " + v);
            } catch (e) {
                log("  " + p + " 讀取失敗: " + e);
            }
        });
        intProps.forEach(function (p) {
            try {
                var m = f.klass.method("get_" + p);
                if (!m) return;
                var v = m.invoke();
                out[p] = v;
                log("  " + p + " = " + v);
            } catch (e) {}
        });
        floatProps.forEach(function (p) {
            try {
                var m = f.klass.method("get_" + p);
                if (!m) return;
                var v = m.invoke();
                out[p] = v;
                log("  " + p + " = " + v);
            } catch (e) {}
        });
    });

    return out;
}

// 等 il2cpp 就緒
function waitAndRun(tries) {
    tries = tries || 0;
    if (typeof Il2Cpp !== "undefined" && Il2Cpp.domain) {
        try {
            var info = readVersionInfo();
            if (info) {
                send({ type: "tos_version", data: info });
                log("=== 完成，把上面的 DisplayVersion 和 VersionKey 填進工具 ===");
                log("version    = " + info.DisplayVersion);
                log("versionKey = " + info.VersionKey);
            }
        } catch (e) {
            log("執行錯誤: " + e);
        }
        return;
    }
    if (tries > 200) { log("il2cpp 一直沒就緒"); return; }
    setTimeout(function () { waitAndRun(tries + 1); }, 100);
}

setTimeout(function () { waitAndRun(0); }, 1500);
