# -*- coding: utf-8 -*-
"""v2.4.2 组件化：i18n 按语言拆分 + 按需懒加载回归。"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

FAIL = []


def check(name, cond, detail=""):
    print(("[ OK ] " if cond else "[FAIL] ") + name +
          ((" | " + str(detail)) if detail != "" and not cond else ""))
    if not cond:
        FAIL.append(name)


def main():
    import novelreader.i18n as i18n
    from novelreader.i18n import locales as L
    from novelreader.i18n.translator import Translator

    print("[1] 包结构与懒加载")
    pkg_dir = os.path.join(BASE, "novelreader", "i18n")
    check("i18n 已是包目录", os.path.isdir(pkg_dir))
    check("存在 4 个语言包模块",
          all(os.path.isfile(os.path.join(pkg_dir, "locales", x + ".py"))
              for x in ("zh_tw", "en", "ja", "ko")))
    check("导入后不加载任何翻译表", L._cache == {}, f"实际 {sorted(L._cache)}")

    i18n.set_lang("en")
    check("仅设置语言仍不加载翻译表", L._cache == {}, f"实际 {sorted(L._cache)}")
    about_en = i18n.T("关于")
    check("英文取词生效", about_en == "About", about_en)
    check("只加载当前语言 en", sorted(L._cache) == ["en"], sorted(L._cache))

    i18n.set_lang("ja")
    check("切到日文后只新增 ja", i18n.T("关于") != "关于" and sorted(L._cache) == ["en", "ja"],
          (i18n.T("关于"), sorted(L._cache)))
    i18n.set_lang("zh_tw")
    check("繁体取词生效", i18n.T("关于") != "关于" and sorted(L._cache) == ["en", "ja", "zh_tw"],
          (i18n.T("关于"), sorted(L._cache)))
    i18n.set_lang("ko")
    check("韩文取词生效", i18n.T("关于") != "关于" and sorted(L._cache) == ["en", "ja", "ko", "zh_tw"],
          (i18n.T("关于"), sorted(L._cache)))

    print("[2] 回退与兼容 API")
    i18n.set_lang("zh")
    check("简体返回原文", i18n.T("关于") == "关于")
    i18n.set_lang("zh_cn")
    check("旧值 zh_cn 回退简体", i18n.get_lang() == "zh" and i18n.T("关于") == "关于", i18n.get_lang())
    i18n.set_lang("not-a-lang")
    check("未知语言回退简体", i18n.get_lang() == "zh" and i18n._LANG == "zh", i18n.get_lang())
    check("未收录词返回原文", i18n.T("__never_translated__") == "__never_translated__")

    fn = i18n.T
    i18n.set_lang("en")
    check("提前绑定的 T 引用仍跟随语言切换", fn("关于") == "About", fn("关于"))
    check("模块级 _LANG 与 get_lang 同步", i18n._LANG == "en" and i18n.get_lang() == "en",
          (i18n._LANG, i18n.get_lang()))
    check("兼容读取 _EN", i18n._EN.get("关于") == "About")
    try:
        getattr(i18n, "_NOT_EXIST")
        unknown_ok = False
    except AttributeError:
        unknown_ok = True
    check("未知属性抛 AttributeError", unknown_ok)

    print("[3] Translator 组件独立实例")
    tr = Translator("ja")
    check("实例语言独立", tr.lang == "ja" and i18n.get_lang() == "en")
    check("实例取词", tr.translate("关于") != "关于", tr.translate("关于"))
    check("实例不影响全局", i18n.T("关于") == "About")
    check("实例未知语言回退", Translator("xx").lang == "zh")

    print("[4] 系统语言检测")
    check("detect_system_lang 返回合法语言",
          i18n.detect_system_lang() in ("zh", "zh_tw", "en", "ja", "ko"))

    i18n.set_lang("zh")
    print("\nRESULT: %s (%d failed)" % ("PASS" if not FAIL else "FAIL", len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())