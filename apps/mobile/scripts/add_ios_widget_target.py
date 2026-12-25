# iOS widget uzantısını (HavameridyenWidget) Xcode projesine bir kez ekler (25 Ara 2026, v1.1). Mac ve Xcode olmadan
# project.pbxproj'a doğrudan yazar; ikinci kez çalıştırılırsa hiçbir şey yapmaz. apps/mobile klasöründen:
#   python3 scripts/add_ios_widget_target.py ios/App/App.xcodeproj/project.pbxproj
# Eklenenler: HavameridyenWidget hedefi (WidgetKit uzantısı, iOS 17+), uygulamaya gömülmesi ve bağımlılığı,
# App/HmWidgetPlugin.swift + App/MainViewController.swift, iki hedefe App Group yetkileri (entitlements),
# iki hedefte sürüm 1.1.0.
import sys

P = sys.argv[1]
s = open(P, encoding="utf-8").read()
if "HavameridyenWidget" in s:
    print("zaten ekli")
    sys.exit(0)

N = iter(range(1, 100))


def nid():
    return "7E57A0%018X" % next(N)


ids = {k: nid() for k in [
    "f_model", "f_views", "f_main", "f_assets", "f_plist", "f_ent", "f_appex", "f_appent", "f_plugin", "f_mvc",
    "b_model", "b_views", "b_main", "b_assets", "b_embed", "b_plugin", "b_mvc",
    "g_widget", "t_widget", "ph_src", "ph_fw", "ph_res", "ph_embed", "proxy", "dep",
    "cfg_debug", "cfg_release", "cfg_list",
]}
I = ids
W = "HavameridyenWidget"


def section_end(name, text):
    global s
    marker = f"/* End {name} section */"
    assert marker in s, marker
    s = s.replace(marker, text + marker, 1)


def section_new(name, text, before):
    global s
    assert before in s, before
    s = s.replace(before, f"/* Begin {name} section */\n{text}/* End {name} section */\n\n" + before, 1)


section_end("PBXBuildFile", f"""\t\t{I['b_model']} /* HmModel.swift in Sources */ = {{isa = PBXBuildFile; fileRef = {I['f_model']} /* HmModel.swift */; }};
\t\t{I['b_views']} /* HmViews.swift in Sources */ = {{isa = PBXBuildFile; fileRef = {I['f_views']} /* HmViews.swift */; }};
\t\t{I['b_main']} /* {W}.swift in Sources */ = {{isa = PBXBuildFile; fileRef = {I['f_main']} /* {W}.swift */; }};
\t\t{I['b_assets']} /* Assets.xcassets in Resources */ = {{isa = PBXBuildFile; fileRef = {I['f_assets']} /* Assets.xcassets */; }};
\t\t{I['b_embed']} /* {W}.appex in Embed Foundation Extensions */ = {{isa = PBXBuildFile; fileRef = {I['f_appex']} /* {W}.appex */; settings = {{ATTRIBUTES = (RemoveHeadersOnCopy, ); }}; }};
\t\t{I['b_plugin']} /* HmWidgetPlugin.swift in Sources */ = {{isa = PBXBuildFile; fileRef = {I['f_plugin']} /* HmWidgetPlugin.swift */; }};
\t\t{I['b_mvc']} /* MainViewController.swift in Sources */ = {{isa = PBXBuildFile; fileRef = {I['f_mvc']} /* MainViewController.swift */; }};
""")

section_new("PBXContainerItemProxy", f"""\t\t{I['proxy']} /* PBXContainerItemProxy */ = {{
\t\t\tisa = PBXContainerItemProxy;
\t\t\tcontainerPortal = 504EC2FC1FED79650016851F /* Project object */;
\t\t\tproxyType = 1;
\t\t\tremoteGlobalIDString = {I['t_widget']};
\t\t\tremoteInfo = {W};
\t\t}};
""", "/* Begin PBXFileReference section */")

section_new("PBXCopyFilesBuildPhase", f"""\t\t{I['ph_embed']} /* Embed Foundation Extensions */ = {{
\t\t\tisa = PBXCopyFilesBuildPhase;
\t\t\tbuildActionMask = 2147483647;
\t\t\tdstPath = "";
\t\t\tdstSubfolderSpec = 13;
\t\t\tfiles = (
\t\t\t\t{I['b_embed']} /* {W}.appex in Embed Foundation Extensions */,
\t\t\t);
\t\t\tname = "Embed Foundation Extensions";
\t\t\trunOnlyForDeploymentPostprocessing = 0;
\t\t}};
""", "/* Begin PBXFileReference section */")

section_end("PBXFileReference", f"""\t\t{I['f_model']} /* HmModel.swift */ = {{isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = HmModel.swift; sourceTree = "<group>"; }};
\t\t{I['f_views']} /* HmViews.swift */ = {{isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = HmViews.swift; sourceTree = "<group>"; }};
\t\t{I['f_main']} /* {W}.swift */ = {{isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = {W}.swift; sourceTree = "<group>"; }};
\t\t{I['f_assets']} /* Assets.xcassets */ = {{isa = PBXFileReference; lastKnownFileType = folder.assetcatalog; path = Assets.xcassets; sourceTree = "<group>"; }};
\t\t{I['f_plist']} /* Info.plist */ = {{isa = PBXFileReference; lastKnownFileType = text.plist.xml; path = Info.plist; sourceTree = "<group>"; }};
\t\t{I['f_ent']} /* {W}.entitlements */ = {{isa = PBXFileReference; lastKnownFileType = text.plist.entitlements; path = {W}.entitlements; sourceTree = "<group>"; }};
\t\t{I['f_appex']} /* {W}.appex */ = {{isa = PBXFileReference; explicitFileType = "wrapper.app-extension"; includeInIndex = 0; path = {W}.appex; sourceTree = BUILT_PRODUCTS_DIR; }};
\t\t{I['f_appent']} /* App.entitlements */ = {{isa = PBXFileReference; lastKnownFileType = text.plist.entitlements; path = App.entitlements; sourceTree = "<group>"; }};
\t\t{I['f_plugin']} /* HmWidgetPlugin.swift */ = {{isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = HmWidgetPlugin.swift; sourceTree = "<group>"; }};
\t\t{I['f_mvc']} /* MainViewController.swift */ = {{isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = MainViewController.swift; sourceTree = "<group>"; }};
""")

section_end("PBXFrameworksBuildPhase", f"""\t\t{I['ph_fw']} /* Frameworks */ = {{
\t\t\tisa = PBXFrameworksBuildPhase;
\t\t\tbuildActionMask = 2147483647;
\t\t\tfiles = (
\t\t\t);
\t\t\trunOnlyForDeploymentPostprocessing = 0;
\t\t}};
""")

# Gruplar: ana gruba widget klasörü, Products'a .appex, App grubuna yeni dosyalar
s = s.replace("""\t\t\t\t504EC3061FED79650016851F /* App */,
\t\t\t\t504EC3051FED79650016851F /* Products */,""", f"""\t\t\t\t504EC3061FED79650016851F /* App */,
\t\t\t\t{I['g_widget']} /* {W} */,
\t\t\t\t504EC3051FED79650016851F /* Products */,""", 1)
s = s.replace("""\t\t\t\t504EC3041FED79650016851F /* App.app */,
""", f"""\t\t\t\t504EC3041FED79650016851F /* App.app */,
\t\t\t\t{I['f_appex']} /* {W}.appex */,
""", 1)
s = s.replace("""\t\t\t\t9582B6822FE993A50072D4E8 /* SceneDelegate.swift */,
""", f"""\t\t\t\t9582B6822FE993A50072D4E8 /* SceneDelegate.swift */,
\t\t\t\t{I['f_mvc']} /* MainViewController.swift */,
\t\t\t\t{I['f_plugin']} /* HmWidgetPlugin.swift */,
\t\t\t\t{I['f_appent']} /* App.entitlements */,
""", 1)
section_end("PBXGroup", f"""\t\t{I['g_widget']} /* {W} */ = {{
\t\t\tisa = PBXGroup;
\t\t\tchildren = (
\t\t\t\t{I['f_main']} /* {W}.swift */,
\t\t\t\t{I['f_model']} /* HmModel.swift */,
\t\t\t\t{I['f_views']} /* HmViews.swift */,
\t\t\t\t{I['f_assets']} /* Assets.xcassets */,
\t\t\t\t{I['f_plist']} /* Info.plist */,
\t\t\t\t{I['f_ent']} /* {W}.entitlements */,
\t\t\t);
\t\t\tpath = {W};
\t\t\tsourceTree = "<group>";
\t\t}};
""")

# Uygulama hedefi: uzantıyı göm ve ona bağlan
s = s.replace("""\t\t\t\t504EC3021FED79650016851F /* Resources */,
\t\t\t);
\t\t\tbuildRules = (
\t\t\t);
\t\t\tdependencies = (
\t\t\t);
\t\t\tname = App;""", f"""\t\t\t\t504EC3021FED79650016851F /* Resources */,
\t\t\t\t{I['ph_embed']} /* Embed Foundation Extensions */,
\t\t\t);
\t\t\tbuildRules = (
\t\t\t);
\t\t\tdependencies = (
\t\t\t\t{I['dep']} /* PBXTargetDependency */,
\t\t\t);
\t\t\tname = App;""", 1)
assert I["ph_embed"] + " /* Embed Foundation Extensions */,\n\t\t\t);" in s

section_end("PBXNativeTarget", f"""\t\t{I['t_widget']} /* {W} */ = {{
\t\t\tisa = PBXNativeTarget;
\t\t\tbuildConfigurationList = {I['cfg_list']} /* Build configuration list for PBXNativeTarget "{W}" */;
\t\t\tbuildPhases = (
\t\t\t\t{I['ph_src']} /* Sources */,
\t\t\t\t{I['ph_fw']} /* Frameworks */,
\t\t\t\t{I['ph_res']} /* Resources */,
\t\t\t);
\t\t\tbuildRules = (
\t\t\t);
\t\t\tdependencies = (
\t\t\t);
\t\t\tname = {W};
\t\t\tproductName = {W};
\t\t\tproductReference = {I['f_appex']} /* {W}.appex */;
\t\t\tproductType = "com.apple.product-type.app-extension";
\t\t}};
""")

s = s.replace("""\t\t\t\t\t\tProvisioningStyle = Automatic;
\t\t\t\t\t};
\t\t\t\t};""", f"""\t\t\t\t\t\tProvisioningStyle = Automatic;
\t\t\t\t\t}};
\t\t\t\t\t{I['t_widget']} = {{
\t\t\t\t\t\tCreatedOnToolsVersion = 16.0;
\t\t\t\t\t\tProvisioningStyle = Automatic;
\t\t\t\t\t}};
\t\t\t\t}};""".replace("}};", "};"), 1)
s = s.replace("""\t\t\t\t504EC3031FED79650016851F /* App */,
\t\t\t);
\t\t};
/* End PBXProject section */""", f"""\t\t\t\t504EC3031FED79650016851F /* App */,
\t\t\t\t{I['t_widget']} /* {W} */,
\t\t\t);
\t\t}};
/* End PBXProject section */""".replace("}};", "};"), 1)
assert f"{I['t_widget']} /* {W} */,\n\t\t\t);\n\t\t}};\n/* End PBXProject".replace("}};", "};") in s

section_end("PBXResourcesBuildPhase", f"""\t\t{I['ph_res']} /* Resources */ = {{
\t\t\tisa = PBXResourcesBuildPhase;
\t\t\tbuildActionMask = 2147483647;
\t\t\tfiles = (
\t\t\t\t{I['b_assets']} /* Assets.xcassets in Resources */,
\t\t\t);
\t\t\trunOnlyForDeploymentPostprocessing = 0;
\t\t}};
""")

s = s.replace("""\t\t\t\t9582B6832FE993A70072D4E8 /* SceneDelegate.swift in Sources */,
""", f"""\t\t\t\t9582B6832FE993A70072D4E8 /* SceneDelegate.swift in Sources */,
\t\t\t\t{I['b_mvc']} /* MainViewController.swift in Sources */,
\t\t\t\t{I['b_plugin']} /* HmWidgetPlugin.swift in Sources */,
""", 1)
section_end("PBXSourcesBuildPhase", f"""\t\t{I['ph_src']} /* Sources */ = {{
\t\t\tisa = PBXSourcesBuildPhase;
\t\t\tbuildActionMask = 2147483647;
\t\t\tfiles = (
\t\t\t\t{I['b_main']} /* {W}.swift in Sources */,
\t\t\t\t{I['b_model']} /* HmModel.swift in Sources */,
\t\t\t\t{I['b_views']} /* HmViews.swift in Sources */,
\t\t\t);
\t\t\trunOnlyForDeploymentPostprocessing = 0;
\t\t}};
""")

section_new("PBXTargetDependency", f"""\t\t{I['dep']} /* PBXTargetDependency */ = {{
\t\t\tisa = PBXTargetDependency;
\t\t\ttarget = {I['t_widget']} /* {W} */;
\t\t\ttargetProxy = {I['proxy']} /* PBXContainerItemProxy */;
\t\t}};
""", "/* Begin PBXVariantGroup section */")


def wcfg(cid, name, debug):
    extra = "\t\t\t\tSWIFT_ACTIVE_COMPILATION_CONDITIONS = DEBUG;\n\t\t\t\tSWIFT_OPTIMIZATION_LEVEL = \"-Onone\";\n" if debug else ""
    return f"""\t\t{cid} /* {name} */ = {{
\t\t\tisa = XCBuildConfiguration;
\t\t\tbuildSettings = {{
\t\t\t\tASSETCATALOG_COMPILER_GLOBAL_ACCENT_COLOR_NAME = "";
\t\t\t\tCODE_SIGN_ENTITLEMENTS = {W}/{W}.entitlements;
\t\t\t\tCODE_SIGN_STYLE = Automatic;
\t\t\t\tCURRENT_PROJECT_VERSION = 1;
\t\t\t\tGENERATE_INFOPLIST_FILE = NO;
\t\t\t\tINFOPLIST_FILE = {W}/Info.plist;
\t\t\t\tIPHONEOS_DEPLOYMENT_TARGET = 17.0;
\t\t\t\tLD_RUNPATH_SEARCH_PATHS = (
\t\t\t\t\t"$(inherited)",
\t\t\t\t\t"@executable_path/Frameworks",
\t\t\t\t\t"@executable_path/../../Frameworks",
\t\t\t\t);
\t\t\t\tMARKETING_VERSION = 1.1.0;
\t\t\t\tPRODUCT_BUNDLE_IDENTIFIER = com.havameridyen.app.widget;
\t\t\t\tPRODUCT_NAME = "$(TARGET_NAME)";
\t\t\t\tSKIP_INSTALL = YES;
{extra}\t\t\t\tSWIFT_EMIT_LOC_STRINGS = YES;
\t\t\t\tSWIFT_VERSION = 5.0;
\t\t\t\tTARGETED_DEVICE_FAMILY = 1;
\t\t\t}};
\t\t\tname = {name};
\t\t}};
"""


section_end("XCBuildConfiguration", wcfg(I["cfg_debug"], "Debug", True) + wcfg(I["cfg_release"], "Release", False))
section_end("XCConfigurationList", f"""\t\t{I['cfg_list']} /* Build configuration list for PBXNativeTarget "{W}" */ = {{
\t\t\tisa = XCConfigurationList;
\t\t\tbuildConfigurations = (
\t\t\t\t{I['cfg_debug']} /* Debug */,
\t\t\t\t{I['cfg_release']} /* Release */,
\t\t\t);
\t\t\tdefaultConfigurationIsVisible = 0;
\t\t\tdefaultConfigurationName = Release;
\t\t}};
""")

# Uygulama hedefi: App Group yetkisi ve sürüm 1.1.0 (uzantının sürümü uygulamanınkiyle aynı olmalı)
n = s.count("\t\t\t\tINFOPLIST_FILE = App/Info.plist;\n")
assert n == 2, n
s = s.replace("\t\t\t\tINFOPLIST_FILE = App/Info.plist;\n", "\t\t\t\tCODE_SIGN_ENTITLEMENTS = App/App.entitlements;\n\t\t\t\tINFOPLIST_FILE = App/Info.plist;\n")
assert s.count("MARKETING_VERSION = 1.0.3;") == 2
s = s.replace("MARKETING_VERSION = 1.0.3;", "MARKETING_VERSION = 1.1.0;")

open(P, "w", encoding="utf-8").write(s)
print("eklendi:", W)
