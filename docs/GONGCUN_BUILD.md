# v2rayNG-GongCun 共存版编译说明

目的：手机上同时安装官方 v2rayNG（旧版，节点配置保留）和本 fork 的最新版，
两个 app 互不覆盖。本 fork 的构建不用改上游代码，全部通过
`scripts/apply-gongcun-patch.py` 在 CI 构建时动态打补丁，同步上游后直接重跑即可。

| 项目 | 官方原版 | 本 fork (GongCun) |
|---|---|---|
| 包名 applicationId | `com.v2ray.ang` | `com.v2ray.ang.gongcun` |
| 桌面名称 | v2rayNG | v2rayNG-GongCun |
| ABI | 全部 | 仅 arm64-v8a |
| flavor | playstore / fdroid | playstore（fdroid 包名为 `com.v2ray.ang.gongcun.fdroid`，未使用） |

## 改包名兼容性处理

只改 applicationId，不改 Gradle `namespace` 和任何 Kotlin 包名
（仍为 `com.v2ray.ang`）。原因：

- HEV 原生库通过 `-DPKGNAME=com/v2ray/ang/service` 用 JNI 绑定
  `com.v2ray.ang.service.TProxyService`（Kotlin 类名），与 applicationId 无关，
  不改也不会加载失败；这也是几百处 Kotlin package/import 不需要改的原因
  （R 类由 namespace 生成）。
- 代码里唯一一处包名判断 `Utils.isXray()` 用的是
  `BuildConfig.APPLICATION_ID.startsWith("com.v2ray.ang")`，新包名仍满足。
- 本来就跟着 applicationId 走、不用改的：`AppConfig.ANG_PACKAGE`、广播 action、
  FileProvider authority（`${applicationId}.cache`）、桌面小部件、WorkManager
  后台进程名、VPN 自身包排除、通知跳转等（均由 `BuildConfig.APPLICATION_ID`
  或 Manifest 的 `${applicationId}` 占位符生成）。

补丁脚本额外处理这些硬编码点（上游同步后脚本会自动重打，锚点失效会报错中止）：

1. `build.gradle.kts` 的 applicationId。
2. `res/xml/shortcuts.xml`（含 fdroid 版）4 个桌面快捷方式的 `targetPackage`
   （`targetClass` 保持不变，因为 Kotlin 类全名没变）。
3. 启动器标签 `app_name` 改为 `v2rayNG-GongCun`，两个图标能区分。
4. `ProfileEditorResult` 的 3 个 Intent extra key 改为
   `${AppConfig.ANG_PACKAGE}.extra.*`，避免双装时跨 app 串扰。
5. 禁用内置更新检查（`UpdateCheckerManager.checkForUpdate` 直接返回无更新）：
   它指向官方仓库发布，原版包名会装不上本 fork。
6. `compile-hevtun.sh` 的 ABIS 收窄为 arm64-v8a（仅 CI 加速用；PKGNAME 不动）。

保留不变：深链接 scheme `v2rayng://` 与原版相同。用浏览器/其他 app 打开这类链接时
系统会让用户选择两个 app 中的一个（可在系统设置里设默认）；订阅、节点数据两边
各自独立，需要在两个 app 里分别导入。

## 签名固定（覆盖安装的关键）

Android 覆盖安装要求：包名相同 + 签名证书相同（且 versionCode 不回退）。
签名由仓库 secrets 固定（与上游 `build.yml` 同名约定）：

| Secret | 内容 |
|---|---|
| `APP_KEYSTORE_BASE64` | keystore 文件的 base64 |
| `APP_KEYSTORE_PASSWORD` | keystore 密码 |
| `APP_KEYSTORE_ALIAS` | 别名，如 `gongcun` |
| `APP_KEY_PASSWORD` | 私钥密码（PKCS12 格式须与 keystore 密码相同） |

首次设置（二选一）：

- 方法 A（省事）：直接运行一次「Build GongCun (Prerelease)」工作流。它发现没有
  secrets 时会生成一个 keystore 完成本次构建，并上传工件
  `gongcun-signing-keystore-BACKUP`。下载里面的 `android_keystore.jks`，
  按下表建好 4 个 secrets（密码：store=`gongcun-store`，key=`gongcun-store`，
  alias=`gongcun`），之后删除该备份工件。**没建 secrets 之前每次构建签名都不同，
  不能覆盖安装**，所以第一次装好后务必先补上 secrets 再发下一版。
- 方法 B（本地生成）：在装有 JDK 的机器上运行
  `bash scripts/generate-keystore.sh`（仓库根目录），按脚本输出把
  `.jks` 的 base64 填入 `APP_KEYSTORE_BASE64`，密码同上表默认值。

警告：keystore 文件全世界独一份，丢了或换了就再也不能覆盖安装，只能卸载重装
（数据丢失）。至少离线备份两份，不要提交进 git（`*.jks` 已被 gitignore）。

验证签名是否稳定：每次构建日志里「Verify APK」一步会打印
`apksigner --print-certs` 的证书 SHA-256，前后一致即正确。

## 日常编译（同步上游之后也是这几步）

> 工作流文件必须在默认分支 master 上才能运行/触发。首次使用时，先把
> `arena/0bd722ad-v2rayng-gongcun` 分支合并到 master（在 fork 首页创建 PR 并合并）。
> fork 第一次用 Actions 时，Actions 页面可能要求先点启用。

1. （同步上游后）确认本 fork 的 master 是最新上游代码（见下一节）。
2. GitHub 仓库 → Actions → 二选一运行：
   - 「Build GongCun (Prerelease)」：发 prerelease（测试/预览用）；
   - 「Build GongCun (Latest)」：发正式 release 并标记为 latest（日常用）。
   两个入口共用同一份核心逻辑（`build-gongcun-core.yml`）、同一包名、
   同一固定签名和同一 versionCode 规则，两个渠道的 APK 可以互相覆盖安装。
3. 构建完成后在仓库的 Releases 里找到 `v<版本>-gongcun`，下载直链 APK
   （`v2rayNG-GongCun-v<版本>-arm64-v8a.apk`，免解压）覆盖安装即可
   （原版 `com.v2ray.ang` 不受影响）；Actions 工件是同名 zip 备份。
4. 可选：Run workflow 时填写 `release_tag`（如 `v2.4.10-gongcun1`）用自定义
   tag 发布；留空则使用滚动 tag `v<版本>-gongcun`，同版本重跑覆盖同名资产。

## 手动同步上游代码

两种方式任选，都是把上游代码合进来，之后补丁脚本会自动重新生效：

- GitHub 网页：fork 首页点「Sync fork」→「Update branch」。
  本 fork 新增的文件（`scripts/`、`.github/workflows/build-gongcun.yml`、
  `docs/`）和 `build.yml` 里去掉 push 触发的改动会自动保留；
  万一 `build.yml` 触发器部分出现冲突，保留「无 push 触发」一侧即可。
- 本地 git：`git remote add upstream https://github.com/2dust/v2rayNG.git`
  后 `git fetch upstream && git merge upstream/master`，推到你的 master。

同步后如果工作流在「Apply GongCun patch」一步报错（上游改了被补丁的锚点代码），
按报错文件更新 `scripts/apply-gongcun-patch.py` 里对应的锚点即可，
脚本是故意失败的而不是静默产出原包名的 APK。

## 本地编译（可选）

```bash
git submodule update --init --recursive
python3 scripts/apply-gongcun-patch.py   # 会改工作区文件，构建完用 git checkout -- . 还原
export NDK_HOME=$ANDROID_HOME/ndk/30.0.16248370   # 版本与 build.yml 一致
bash compile-hevtun.sh && cp -r libs V2rayNG/app/
# 再按 .github/workflows/build.yml 的做法下载对应 tag 的 libv2ray.aar 到 V2rayNG/app/libs/
cd V2rayNG && ./gradlew assemblePlaystoreRelease -PABI_FILTERS=arm64-v8a \
  -Pandroid.injected.signing.store.file=../gongcun.jks \
  -Pandroid.injected.signing.store.password=gongcun-store \
  -Pandroid.injected.signing.key.alias=gongcun \
  -Pandroid.injected.signing.key.password=gongcun-store
```

注意：补丁脚本会直接改工作区文件，在本地仓库验证后请 `git checkout -- <Files>`
还原（`scripts/`、`docs/` 等新增文件不受影响）。

## 自定义多共存版工作流（Build GongCun Custom）

仓库里另有第三个独立入口「GongCun 自定义版（多共存）」
（`.github/workflows/build-gongcun-custom.yml`，中文注释详细），
不影响 Prerelease / Latest 两个旧入口。触发时可填：

- 显示版本 `version_name`：如 `2.4.11-test`。留空 = 上游版本。
- 包名 `package_name`：如 `com.v2ray.ang.life`。留空 = 随机生成
  `com.v2ray.ang.r<8位随机数>`。严禁用原版包名 `com.v2ray.ang`（会报错中止）。
- 桌面名称 `app_label`：如 `地下室`。留空 = 随机 `v2rayNG-<6位数字>`。
- 安装版本号基础值 `version_code`：实际安装码 = 4000000 + 该值。
  留空 = 按时间自动递增（避免降级拦截）；手填必须大于已装版本。
- 发布标签 `release_tag`：留空 = `custom-<包名>-v<版本>`。

关键规则：随机包名每次都是新 app，想覆盖升级必须复用上次的包名和更高的
安装码；签名复用同一组 secrets，同包名之间可覆盖、不同包名共存。
APK 文件名为 `v2rayNG-GongCun-v<版本>-<包名>-<桌面名称>-arm64-v8a.apk`
（桌面名称含中文时文件名段用其编码短码，包内桌面名仍为中文），
以 prerelease 直链发布在对应 tag 下。

## 常见问题

- **安装提示签名不一致 / INSTALL_FAILED_UPDATE_INCOMPATIBLE**：手机上现装的那一版
  不是用同一把 key 签的。先确认 secrets 没换、没有在补 secrets 之前已经装了
  「临时签名」版；临时版只能卸载后才能装固定签名版。
- **安装提示版本回退（INSTALL_FAILED_VERSION_DOWNGRADE）**：上游这次的
  versionCode 小于手机上已有版本。等上游升版、或先卸载现有 GongCun 再装。
- **Fetch AndroidLibXrayLite tag 失败**：上游子模块没停在已发布的 tag 上，
  不是本 fork 的问题，等上游修正或按 build.yml 说明处理。
- **补丁脚本锚点失败**：上游改了相关代码，更新脚本锚点后重新提交推送。
