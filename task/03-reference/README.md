# 霜岸电桩官网 · 参考成品

园区充电设施服务商的四页官网：首页、案例库、案例页、合作咨询。零构建、零外链，字体取系统自带。

## 运行

- 直接双击 `index.html`。
- 或起本地服务。在 `task/` 目录里：

  ```
  python -m http.server 4173 --directory 03-reference
  ```

  在仓库根目录里：

  ```
  python -m http.server 4173 --directory task/03-reference
  ```

  然后打开 `http://localhost:4173/`。

页面：

| 页面 | 地址 | 内容 |
|---|---|---|
| 首页 | `index.html` | 首屏左文右示意图、三项能力、精选案例入口、页脚咨询入口 |
| 案例库 | `cases.html` | 五个控件、读数条、案例卡 |
| 案例页 | `case.html?id=SA-L01` | 按案例编号显示派生指标，可加入咨询单；返回案例库时保留筛选 |
| 合作咨询 | `contact.html` | 咨询单、留言表单与合作流程 |

## 重新生成数据

案例数据由 `tools/gen_data.py` 按写死的种子生成，同时写出 `02-inputs/cases.csv` 与 `03-reference/assets/cases.js`。在 `task/` 目录里执行 `python tools/gen_data.py`，在仓库根目录里执行 `python task/tools/gen_data.py`。重跑得到的两个文件与仓库里的逐字节一致。

## 判定

```
python 04-rubric/check.py            # 在 task/ 目录里
python task/04-rubric/check.py       # 在仓库根目录里
```

需要 Python 3 与 Playwright（`pip install playwright` 后 `playwright install chromium`）。退出码：0 全部通过；1 有判据不通过；2 缺依赖或页面打不开（打印 SKIP，不算通过）。

输出固定为 UTF-8、LF。在 `chcp 936` 的 cmd 里用 `findstr` 匹配中文时请先 `chcp 65001`；重定向到文件与 PowerShell 7 不受影响。

输出可以重定向到仓库根目录（例如 `python task/04-rubric/check.py > out.txt`），判定脚本会忽略自己的输出文件（按 inode 与表头内容两种方式识别，cmd 与 PowerShell 的重定向都覆盖）；不要把别的文件放进仓库。

## 口径

- 回收期（月）= `invest_cents` ÷ `monthly_saving_cents`，四舍五入到 1 位小数。
- 单桩投资（万元）= `invest_cents` ÷ `pile_count` ÷ 1000000，四舍五入到 2 位小数。
- 最短回收期 = 匹配案例回收期的最小值；平均单桩投资 = 匹配案例 `invest_cents` 之和 ÷ `pile_count` 之和。
- 车位或日均时长与案例相差超过 20% 的案例不计入，正好 20% 的计入。
- 排序并列时按案例编号升序。

完整口径与版式规范见 `01-brief/需求原文.md`。

## 边界

- 不含后台与邮件发送：合作咨询页的「查对后发送」是本地查对后的成功态。
- 不含移动端适配：首屏按 1440×900 与 1280×800 两个桌面视口设计。
- 咨询单存在浏览器本地存储（localStorage）里。
