# RA-1 素材读取与校验记录 · #2167

`CJLioUser` 随包读取 `Resources/Redesign/assets.v1.json`。`LioRedesignAssets.asset(id:)` 按 ID 返回素材、尺寸、主色、双语替代文字和可选的双语钩子。`assets(city:kind:)` 按清单顺序返回对应城市和类型的全部记录。`image(id:)` 在主线程加载随包插图。缺图时返回空，由各屏显示原来的占位。

```swift
let cover = LioRedesignAssets.asset(id: "city.beijing.cover.wide")
let ideas = LioRedesignAssets.assets(city: "beijing", kind: .idea)
let thumbnail = LioRedesignAssets.image(id: "idea.beijing.hutong")
```

自行决定用十六进制字符串返回主色，让各屏复用自己的渲染逻辑。Swift 包逐项处理素材清单和图册。NOTICE 用于仓库里的来源记录，图解 JSON 和字体各随对应票单独注册。Swift 包只增加资源注册项，现有 Python 测试入口只增加一组素材测试。纯色测试图用独立 ID，无城市归属。校验按实际解码的像素尺寸和文件字节数，允许按原比例缩小以满足体积上限。资源目录只接受已登记图、图册元数据、约定的 JSON 和说明、字体子目录。说明、JSON、字体按各自的文件格式核对。

真机项转 #2139。由后续接入屏幕一起验证资源能正常加载，缺图时占位正常。

构建检查和随包读取均采用严格 JSON 解码。清单内的重复键会被拒绝，避免校验和读图取到不同的资源名。
无效 Unicode 标量和非有限数值同样会被拒绝。图册分组保持平面的查询名称，启用分组命名空间会让素材校验报错。
