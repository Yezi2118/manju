# Semi Design 组件库深度学习报告

> **生成日期**：2026-10-13
> **基准版本**：源码 `2.89.2-alpha.3`；组件库 latest `2.104.0`
> **数据来源**：Semi 官方文档 + `@douyinfe/semi-foundation` / `@douyinfe/semi-ui` 真实源码
> **组件清单**：94 个；文档口径「80+ 标准组件 / 70+ 开箱即用组件」

---

## 一、源码架构：F/A 分层（Foundation / Adapter）——最有价值的工程部分

### 1.1 架构来源与定位

在 `@douyinfe/semi-foundation/base/foundation.ts` 与 `@douyinfe/semi-ui/_base/baseComponent.tsx` 的文件头注释里，官方明确写出了设计来源：

> "The Semi Foundation / Adapter architecture split was inspired by Material Component For Web (material-components-web). We re-implemented our own code based on the principle and added more functions we need according to actual needs."

即：**F/A 分层借鉴了 Google Material Components for Web 的 Foundation/Adapter 模式**，Semi 在此原则上重写并按实际需求扩展。

Introduction 文档的「跨框架技术方案」章节给出了目的：

> "将每个组件的 JavaScript 拆分为两部分：Foundation 和 Adapter，这使得我们可以通过仅重新实现适配器来跨框架重用 Foundation 代码，例如 React、Vue、Angular、Svelte 或者 WebComponent。"

- **Foundation**：包含最能代表 Semi 组件交互的**业务逻辑**（UI 行为触发后的计算、分支判断），**不直接操作或引用 DOM**；任何需要 DOM 操作 / 驱动渲染更新的部分都委派给 Adapter。
- **Adapter**：一个**接口**，具有 Foundation 实现业务逻辑所需的全部方法，并负责 **1) 组件 DOM 结构声明**、**2) 所有跟 DOM 操作/更新相关的逻辑**（setState、getState、addEventListener、removeListener 等）。

一句话概括：**Foundation = 框架无关的大脑（纯逻辑），Adapter = 框架相关的四肢（DOM/渲染/状态）**。

### 1.2 基类：`BaseFoundation` 如何定义 Adapter 契约

`@douyinfe/semi-foundation/base/foundation.ts` 定义了通用适配器接口 `DefaultAdapter`：

```ts
export interface DefaultAdapter<P = Record<string, any>, S = Record<string, any>> {
    getContext(key: string): any;
    getContexts(): any;
    getProp(key: string): any;
    getProps(): P;
    getState(key: string): any;
    getStates(): S;
    setState<K extends keyof S>(s: Pick<S, K>, callback?: any): void;
    getCache(c: string): any;
    getCaches(): any;
    setCache(key: any, value: any): void;
    stopPropagation(e: any): void;
    persistEvent: (event: any) => void
}
```

`BaseFoundation` 的核心设计：
- 构造时 `this._adapter = { ...BaseFoundation.defaultAdapter, ...adapter }`，用 `noop` 兜底，保证任何适配器方法缺失都不会崩。
- 对外暴露统一的 `getProp / getProps / getState / getStates / setState / getContext / getCache / setCache / stopPropagation` 等**转发方法**——Foundation 内部永远通过这些转发方法访问数据，而**不直接碰 React 的 props/state**。
- 静态 `cssClasses / strings / numbers` getter 是预留的「每个组件应实现自己的常量枚举」约定。
- `init() / destroy()` 是生命周期钩子（子类覆写：注册/注销事件）。
- `_isControlledComponent(key='value')` / `_isInProps(key)`：**判断受控/非受控组件的通用能力**，靠 `key in props` 实现——这是 Semi 所有组件「传入 value 即受控」这一统一约定的底层。

### 1.3 React 侧：`BaseComponent` 实现 Adapter

`@douyinfe/semi-ui/_base/baseComponent.tsx` 是 React 适配器的基类，它把 React 的 props/state/context/cache 映射成 Foundation 需要的方法：

```ts
get adapter(): DefaultAdapter<P, S> {
    return {
        getContext: key => this.context?.[key],
        getContexts: () => this.context,
        getProp: key => this.props[key],
        getProps: () => this.props,
        getState: key => this.state[key],
        getStates: () => this.state,
        setState: (states, cb) => this.setState({ ...states } as S, cb),
        getCache: key => key && this.cache[key],
        getCaches: () => this.cache,
        setCache: (key, value) => key && (this.cache[key] = value),
        stopPropagation: e => { try { e.stopPropagation(); e.nativeEvent && e.nativeEvent.stopImmediatePropagation(); } catch (error) {} },
        persistEvent: (e) => e && e.persist && typeof e.persist === 'function' ? e.persist() : null
    };
}
```

注意 `persistEvent` 的实现——它专门调用 React 的合成事件 `e.persist()`，这正是 **Adapter 层承载「框架特有概念」**的典型证据：Foundation 只声明「需要持久化事件」这个能力，React 用 `e.persist()` 实现，Vue 可以用别的实现。

`BaseComponent` 生命周期与 Foundation 绑定：

```ts
componentDidMount() { this.foundation && typeof this.foundation.init === 'function' && this.foundation.init(); }
componentWillUnmount() { this.foundation && this.foundation.destroy(); this.cache = {}; }
```

子类组件（如 `Table`）在 `get adapter()` 里 `{ ...super.adapter, ...具体组件方法 }`，即**在通用适配器上叠加组件专属方法**。

### 1.4 常量共享：`cssClasses` / `strings` / `numbers` 模式

以 `@douyinfe/semi-foundation/button/constants.ts` 为例（全文仅 20 行）：

```ts
import { BASE_CLASS_PREFIX } from '../base/constants';

const cssClasses = { PREFIX: `${BASE_CLASS_PREFIX}-button` };

const strings = {
    sizes: ['default', 'small', 'large'],
    iconPositions: ['left', 'right'],
    htmlTypes: ['button', 'reset', 'submit'],
    btnTypes: ['primary', 'secondary', 'tertiary', 'warning', 'danger'],
    themes: ['solid', 'borderless', 'light', 'outline'],
    DEFAULT_ICON_SIZE: 'default',
    DEFAULT_ICON_POSITION: 'left',
} as const;

const numbers = {};
export { cssClasses, strings, numbers };
```

`BASE_CLASS_PREFIX` 来自 `@douyinfe/semi-foundation/base/env.ts`，全文只有一行：

```ts
export const BASE_CLASS_PREFIX = 'semi';
```

**这套模式的价值：**
1. **`cssClasses`**：类名前缀统一由 `BASE_CLASS_PREFIX` 派生，因此「替换 CSS 选择器前缀」（webpack/vite 插件的 `prefixCls` 参数，如 `.custom-button`）可以从一个源头全局生效。
2. **`strings`**：枚举值（size/theme/type…）在 Foundation 与 UI 层共享。UI 层 `PropTypes.oneOf(strings.SIZES)` 做运行时校验，`interface.ts` 用 `ArrayElement<typeof strings.SIZES>` 做 TS 类型推导——**同一份常量同时驱动 JS 逻辑、PropTypes 校验和 TS 类型**，杜绝「文档/类型/实现三处不一致」。
3. **`numbers`**：魔法数字（默认宽度、间距、虚拟化行高）集中管理。

Table 的常量文件（`@douyinfe/semi-foundation/table/constants.ts`，124 行）是放大版范例，展示了更完整的体系：

```ts
const cssClasses = {
    PREFIX: `${BASE_CLASS_PREFIX}-table`,
    TABLE: `${BASE_CLASS_PREFIX}-table`,
    WRAP: `${BASE_CLASS_PREFIX}-table-wrapper`,
    THEAD: `${BASE_CLASS_PREFIX}-table-thead`,
    TR: `${BASE_CLASS_PREFIX}-table-row`,
    TH: `${BASE_CLASS_PREFIX}-table-row-head`,
    TD: `${BASE_CLASS_PREFIX}-table-row-cell`,
} as const;

const strings = {
    SIZES: ['small', 'default', 'middle'],
    LAYOUTS: ['', 'auto', 'fixed'],
    PAGINATION_POSITIONS: ['bottom', 'top', 'both'],
    SORT_DIRECTIONS: ['ascend', 'descend'],
    FIXED_SET: [false, true, 'left', 'right'],
    ALIGNS: ['left', 'right', 'center'],
    DEFAULT_KEY_COLUMN_SELECTION: 'column-selection',
    DEFAULT_KEY_COLUMN_EXPAND: 'column-expand',
    DEFAULT_KEY_COLUMN_SCROLLBAR: 'column-scrollbar',
    DEFAULT_COMPONENTS: { table:'table', header:{...}, body:{...}, footer:{...} },
    EXPAND_RELATED_PROPS: ['expandedRowRender','dataSource','hideExpandedColumn','childrenRecordName','rowExpandable'],
} as const;

const numbers = {
    DEFAULT_PAGE_SIZE: 10,
    DEFAULT_WIDTH_COLUMN_EXPAND: 60,
    DEFAULT_INDENT_WIDTH: 20,
    DEFAULT_CELL_PADDING_LEFT: 16,
    ...
    DEFAULT_VIRTUALIZED_ROW_HEIGHT,   // 由 line-height + border + padding 推导得出
    DEFAULT_VIRTUALIZED_ROW_MIDDLE_HEIGHT,
    DEFAULT_VIRTUALIZED_ROW_SMALL_HEIGHT,
};
```

这里 `numbers` 里的虚拟化行高是**用基础常量组合推导**的（`DEFAULT_CELL_LINE_HEIGHT + 上下 border + 上下 padding`），体现了「常量组合而非硬编码」的工程习惯。

### 1.5 完整链路：以 Table 为例

**（1）文件组织**（`get_component_file_list Table` 返回 38 个文件）：

- Foundation 侧（`@douyinfe/semi-foundation/table/`）：`foundation.ts`（主逻辑，1455 行）、`bodyFoundation.ts`、`cellFoundation.ts`、`tableRowFoundation.ts`、`tableSelectionCellFoundation.ts`、`utils.ts`、`constants.ts`、以及 6 个 `.scss`（`table.scss / animation.scss / mixin.scss / rtl.scss / variables.scss / operationPanel.scss`）。
- UI 侧（`@douyinfe/semi-ui/table/`）：`Table.tsx`（1793 行主组件）、`index.tsx`（门面）、`interface.ts`（412 行类型）、`ResizableTable.tsx`、`Column.tsx`、`ColumnFilter.tsx`、`ColumnSorter.tsx`、`HeadTable.tsx`、`Body/`（`index.tsx` / `BaseRow.tsx` / `ExpandedRow.tsx` / `SectionRow.tsx`）等。

**（2）门面模式**（`@douyinfe/semi-ui/table/index.tsx`，仅 52 行）：

```tsx
class Table<RecordType> extends React.PureComponent<TableProps<RecordType>> {
    static Column = Column;                       // 挂载子组件
    static __SemiComponentName__ = "Table";       // 全局配置识别名
    static DEFAULT_KEY_COLUMN_SELECTION = strings.DEFAULT_KEY_COLUMN_SELECTION;
    static DEFAULT_KEY_COLUMN_EXPAND = strings.DEFAULT_KEY_COLUMN_EXPAND;
    static propTypes = { ...NormalTable.propTypes, resizable: ... };
    static defaultProps = getDefaultPropsFromGlobalConfig(Table.__SemiComponentName__, { hideExpandedColumn: true });
    static contextType = ConfigContext;

    render() {
        const direction = this.props.direction ?? this.context.direction;  // 从 ConfigProvider 读 RTL
        if (props.resizable) return <ResizableTable {...props} ref={this.tableRef} direction={direction} />;
        else return <NormalTable {...props} ref={this.tableRef} direction={direction} />;
    }
}
export * from './interface';   // 类型从门面再导出
export default Table;
```

门面职责：把 `NormalTable`（普通表）与 `ResizableTable`（可拖拽列宽表）按 `resizable` 分流；从 `ConfigContext` 读取全局 `direction`（RTL）；统一 `defaultProps` 与 `__SemiComponentName__`（供 `getDefaultPropsFromGlobalConfig` 实现全局默认配置）；并 `export * from './interface'` 让类型一并暴露。

**（3）Adapter 实现**（`@douyinfe/semi-ui/table/Table.tsx` 的 `get adapter(): TableAdapter<RecordType>`）——这是最能说明「Adapter 干什么」的地方。它返回的对象里全是 DOM/状态操作：

```ts
get adapter(): TableAdapter<RecordType> {
    return {
        ...super.adapter,                                   // 继承 BaseComponent 通用适配器
        resetScrollY: () => { /* 操作 this.bodyWrapRef / wrapRef 的 DOM，scrollTop/scrollIntoView */ },
        setSelectedRowKeys: selectedRowKeys => this.setState({ rowSelection: { ..., selectedRowKeysSet: new Set(selectedRowKeys) } }),
        setExpandedRowKeys: expandedRowKeys => this.setState({ expandedRowKeys: [...expandedRowKeys] }),
        setHoveredRowKey: hoveredRowKey => { this.store.setState({ hoveredRowKey }); },   // 走外部 Store（非 React state）
        setHeadWidths: (headWidths, index = 0) => { if (!equalWith(...)) this.setState(state => ({...})); },
        getCellWidths: (flattenedColumns, flattenedWidths, ignoreScrollBarKey) => { /* 计算列宽，依赖 flattenDeep(this.state.headWidths) */ },
        useFixedHeader: () => { const { scroll, sticky } = this.props; return get(scroll,'y') ? true : (sticky ? true : false); },
        getTableLayout: () => { /* 依据 flattenColumns 的 ellipsis/fixed 与 useFixedHeader 决定 'fixed'|'auto' */ },
        notifyChange: (...args) => this.props.onChange(...args),        // 回调透传
        notifyExpand: (...args) => this.props.onExpand(...args),
        notifySelect: (...args) => this._invokeRowSelection('onSelect', ...args),
        stopPropagation(e) { /* e.stopPropagation + e.nativeEvent.stopImmediatePropagation */ }
    };
}
```

关键点：
- **DOM 操作（`resetScrollY`、测量列宽 `setHeadWidths/getHeadWidths/getCellWidths`）全部落在 Adapter**，Foundation 只调用这些方法名。
- **通知型方法（`notifyChange/notifyExpand/notifySelect/...`）**是 Foundation → 用户的回调出口，统一在 Adapter 里 `this.props.onXxx(...)`。
- **性能敏感的 hover 状态走 `Store`**（`@douyinfe/semi-foundation/utils/Store`）而非 React state，避免整表重渲染——这是 Adapter 决定「用什么机制存状态」的自由度体现。

**（4）Foundation 主逻辑**（`@douyinfe/semi-foundation/table/foundation.ts`）：

```ts
class TableFoundation<RecordType> extends BaseFoundation<TableAdapter<RecordType>> {
    memoizedWithFnsColumns, memoizedFilterColumns, memoizedFlattenFnsColumns, memoizedPagination;  // memoizeOne 缓存
    static initColumnsFilteredValueAndSorterOrder(columns) {...}
    static initFilteredValue(column) {...}
    static initSorterOrder(column) {...}
    constructor(adapter) { ... }
    init() { ... }
    initExpandedRowKeys({ groups }) { ... }
    initSelectedRowKeys({ disabledRowKeys }) { ... }
    getFilteredSortedDataSource(dataSource, queries) { ... }
    getCurrentPageData(dataSource?, pagination?, queries?) { ... }
    groupDataSource(dataSource, groupBy?) { ... }
    ...
}
```

其中 `getFilteredSortedDataSource` 的完整实现是纯逻辑，完全不碰 DOM：

```ts
getFilteredSortedDataSource(dataSource, queries) {
    const filteredDataSource = this.filterDataSource(dataSource, queries.filter(query => {
        const currentFilteredValue = query.filteredValue ? query.filteredValue : query.defaultFilteredValue;
        return isFunction(query.onFilter) && Array.isArray(currentFilteredValue) && currentFilteredValue.length;
    }));
    const sortedDataSource = this.sortDataSource(filteredDataSource, queries.filter(q => q && isFunction(q.sorter)));
    return sortedDataSource;
}
```

**（5）子 Foundation 拆分**：`bodyFoundation.ts`（144 行）展示了 Foundation 也可以再分层。`TableBodyFoundation extends BaseFoundation<BodyAdapter>`，其中 `BodyAdapter` 在 `DefaultAdapter` 基础上扩展：

```ts
export interface BodyAdapter<P, S> extends DefaultAdapter<P, S> {
    setVirtualizedData: (virtualizedData: any[], cb: () => void) => void;
    setCachedExpandBtnShouldInRow: (cachedExpandBtnShouldInRow: boolean) => void;
    setCachedExpandRelatedProps: (cachedExpandRelatedProps: string[]) => void;
    observeBodyResize: (bodyWrapDOM: any) => void;
    unobserveBodyResize: () => void;
}
```

其 `flattenData(dataSource, level, parentKeys, childrenKeys)` 是**纯递归算法**：处理分组（`groups` 是 `Map`）、展开态（`expandedRowKeys`）、`expandedRowRender`、树形 children，产出扁平数组供虚拟化渲染——逻辑复杂但零 DOM 依赖，可被任意框架复用。`observeBodyResize` 里只是**声明**「用 ResizeObserver 监听 body 尺寸变化」，具体 `this._adapter.observeBodyResize(bodyDOM)` 由 React 侧实现。

**（6）工具层**：
- `@douyinfe/semi-foundation/table/utils.ts`（510 行）：纯函数工具集，如 `isFixedLeft/isFixedRight/isAnyFixedRight`、`getRecordKey(record, rowKey)`、`isExpanded/isSelected/isDisabled`、`flattenColumns`、`assignColumnKeys`、`getScrollbarColumnWidth`、`isTreeTable`、`getRTLAlign/getRTLFlexAlign`（**RTL 的对齐反转逻辑放在框架无关的 Foundation 工具里**）、`shouldShowEllipsisTitle`。注意它直接 `import { strings, numbers } from './constants'`——常量共享。
- `@douyinfe/semi-ui/table/utils.ts`（162 行）：**框架相关**工具，如 `measureScrollbar(direction)`（真实创建 DOM 测量滚动条宽）、`amendTableWidth`、`mergeComponents`、`getNextSortOrder`、`mergeColumns`、`logger`。**这正是 F/A 分层的分界线**：需要真实 DOM 的测量工具放 UI 层，纯计算工具放 Foundation 层。

### 1.6 为什么这样能实现跨框架复用（结论）

1. **逻辑与渲染彻底解耦**：所有分支判断、数据变换、状态机在 Foundation；Foundation 通过 `_adapter` 的抽象方法读写状态、触发回调，从不 import React。
2. **Adapter 是一个显式接口**：`TableAdapter` / `BodyAdapter` 用 TS interface 把「框架必须提供的能力」写成契约。换框架 = 实现一份新 Adapter（把 `setState` 映射到 Vue 的响应式、把 `persistEvent` 映射到框架事件系统、把 `observeBodyResize` 映射到框架的 ref 生命周期）。
3. **常量单一来源**：`cssClasses/strings/numbers` 由 Foundation 拥有、UI 层消费，换框架时类名/枚举/数值不变，样式（`.scss` 也在 Foundation 目录）也能复用。
4. **样式层与逻辑层同源**：`@douyinfe/semi-foundation/table/table.scss` 等样式文件放在 Foundation 包内，由 UI 组件 `import`（如 `Table.tsx` 里 `import '@douyinfe/semi-foundation/table/table.scss'`），实现「逻辑 + 样式」一起跨框架复用，UI 层只负责 JSX 结构。
5. **Foundation 独立开源（MIT）**：Introduction 明确「Foundation 层同样基于 MIT 协议开源，我们会在未来的迭代中始终保持其代码实现的框架无关性」，并邀请社区把 Semi 带到更多平台。
6. **2.0 用 TS 重写**：文档指出重写目的是「期望在多框架迁移适配过程中依然能有良好的开发体验以及质量保障」——强类型让 Adapter 契约更可靠。

> 官方当前仅落地了 React Adapter（引入 `semi-ui` 即用），但 WebComponent 是「重点关注方向」。真正落地的跨框架证据是 **React 19 的 adapter 模式**（见第五节），它正是「用 adapter 隔离框架差异」思想的实战：`@douyinfe/semi-ui/react19-adapter` 把 `createRoot` 注入内部，从而让同一份 Semi 代码同时兼容 React 16/17/18/19。

---

## 二、关键组件 API 模式提炼

### 2.1 Tree 树形控件（导航类）

**受控/非受控统一约定**：`value` 受控 + `defaultValue`；`expandedKeys` 受控 + `defaultExpandedKeys`。

核心 API 模式：
- **选择模型**：`multiple`（多选）、`checkRelation: 'related' | 'unRelated'`（v2.5.0，节点选中是否联动）、`disableStrictly`（严格禁用：disabled 节点不受父子联动影响，v1.4.0）、`leafOnly`（v1.18.0，多选时 onChange/标签只含叶子）、`autoMergeValue`（v2.61.0，选中父节点时 value 不含子孙）。
- **展开控制**：`defaultExpandAll`（仅初始化生效）vs `expandAll`（v1.30.0，数据动态更新仍生效）；`expandAction: false | 'click' | 'doubleClick'`（v0.35.0）；`autoExpandParent`。
- **搜索**：`filterTreeNode`（默认按 `treeNodeFilterProp`，默认 `label`）、`showFilteredOnly`、`searchRender`（设 `false` 隐藏内部搜索框）、`searchPosition`、`onSearch(input, filteredExpandedKeys)`（v2.38.0）。
- **数据格式**：`treeData: TreeNodeData[]`（`key` 必填唯一，`label/value/icon/disabled/isLeaf`）；`treeDataSimpleJson`（key→key+label，value→value）；`keyMaps`（v2.47.0，自定义字段名）。
- **虚拟化**：`virtualize: { height, width, itemSize }`（`itemSize` 必传，开启后关闭动画）。
- **异步加载**：`loadData(treeNode) => Promise` + `isLeaf` + `loadedKeys/onLoad`。
- **拖拽**：`draggable` + `onDrop/onDragStart/onDragEnter/onDragOver/onDragLeave/onDragEnd`（v1.8.0，**不支持与虚拟化同时使用**）；`dropPosition/dropToGap/pos` 语义。
- **高级定制**：`renderLabel(label, data, searchWord)`（v1.6.0）、`renderFullLabel(data)`（v1.7.0，接管整行渲染，v1.27.0 起可与 draggable 同用）。
- **Methods**（ref）：`search(value)`、`scrollTo({key, align})`（v2.18.0）。
- **A11y**：自动设置 `role=tree/treeitem`、`aria-disabled/aria-checked/aria-selected/aria-level`。

### 2.2 DatePicker 日期选择器（输入类）

**核心是 `type` 枚举驱动**：`'date' | 'dateRange' | 'dateTime' | 'dateTimeRange' | 'month' | 'monthRange'`（`monthRange` v2.32.0）。

- **日期引擎**：采用 **date-fns v2.9.0**（token：`y` 年 / `M` 月 / `d` 日 / `H` 时 / `m` 分 / `s` 秒），`format` 默认与 type 对应；多值默认用英文逗号分隔。
- **面板尺寸**：`density: 'default' | 'compact'`。
- **多选**：`multiple`（仅 `type="date"`）+ `max`。
- **范围交互**：`syncSwitchMonth`（双面板同步切月）、`startDateOffset/endDateOffset`（单击选范围，如周选择）、`rangeSeparator`（默认 `~`）。
- **禁用**：`disabledDate(date, options)`（`options.rangeStart/rangeEnd/rangeInputFocus`）、`disabledTime(date, panelType)`（返回值透传给 TimePicker）、`disabledTimePicker`、`hideDisabledOptions`。
- **确认式选择**：`needConfirm`（仅 dateTime/dateTimeRange）+ `onConfirm/onCancel`。
- **快捷方式**：`presets: Array<PresetType | (() => PresetType)>`（v2.52 起 start/end 支持函数）、`presetPosition`（v2.18.0）、`onPresetClick`。
- **插槽**：`topSlot/bottomSlot`（+ v2.65.0 的 `leftSlot/rightSlot`）、`insetInput`（v2.7.0，面板内嵌输入框）。
- **自定义渲染**：`triggerRender`（完全自定义触发器）、`renderDate(dayNumber, fullDate)`、`renderFullDate(dayNumber, fullDate, dayStatus)`。
- **时区**：支持 `timeZone`（文档在 disabledDate 处提到「第一个参数为你选择的时区下时间」）。
- **Methods**：`open() / close() / focus(type?) / blur()`（v2.31.0）。
- **A11y**：触发器 `aria-label`（未选 `Choose date`，已选 `Change date`）；面板月 `role=grid`、周 `role=row`、格子 `gridcell`；多选时月 `aria-multiselectable=true`。

### 2.3 Upload 上传（输入类）

**核心是「生命周期钩子 + 受控文件列表」模式**：

- **触发**：`action`（必填上传地址）、`uploadTrigger: 'auto' | 'custom'`（自定义时用 ref 的 `upload()`）。
- **选择**：`accept`（后缀名优先推荐，MIME 次之；不匹配触发 `onAcceptInvalid`）、`multiple`、`directory`、`capture`、`addOnPasting`（v2.43.0，Ctrl/⌘+V 粘贴图片）。
- **限制**：`limit`、`maxSize/minSize`（KB）+ `onSizeError/onExceed`。
- **钩子链（最核心）**：`beforeUpload(buProps) => boolean | object | Promise`（可异步校验，reject 阻止上传）→ `transformFile(file)` → `afterUpload(auProps) => afterUploadResult`（`xhr.onload` 后触发，不支持异步）→ `beforeRemove/beforeClear`（返回 false / Promise.reject 阻止）。
- **自定义请求**：`customRequest({ file, onProgress, onError, onSuccess, ... })`，用户自行接管上传并调用回调驱动 UI。
- **受控**：`fileList`（受控）/ `defaultFileList`；`uid` 必须唯一（强依赖，defaultFileList 需自行保证不重复）。
- **展示**：`listType: 'list' | 'picture'`（图片墙）、`showPicInfo`、`picWidth/picHeight`（v2.42.0）、`hotSpotLocation: 'start' | 'end'`（v2.5.0）。
- **定制渲染**：`renderFileItem / renderFileOperation / renderThumbnail / renderPicPreviewIcon / renderPicInfo / previewFile / fileListTitle`（v2.75.0，支持函数形式自定义标题+清空按钮）。
- **图片裁切**：`crop: boolean | CropProps`（v2.97.0，`shape: 'round'` 圆形裁切）、`beforeCrop`、`cropModalProps`、`onCropError`。
- **Methods**：`insert(files, index?)`（v2.2.0）、`upload()`、`openFileDialog()`（v2.21.0）。
- **A11y**：可点击元素 `role=button`，文件列表 `role=list` + `aria-label`。
- **已知坑**：`Form.Upload` 中 `props.name` 与 Field 冲突，需用 `fileName`。

### 2.4 Cascader 级联选择（输入类）

**定位差异（文档明确对比 TreeSelect）**：TreeSelect 核心是**目标节点**（层级只是筛选手段）；Cascader 核心是**路径**（从根到叶的完整路径），常用于地理位置、商品分类。

- **数据**：`treeData: CascaderData[]`（`label/value` 必填，`children/disabled/isLeaf/loading`）；`keyMaps`（v2.100.0）。
- **选择**：`multiple`、`changeOnSelect`（允许选父级）、`leafOnly`（v2.2.0）、`autoMergeValue`（父选中时 value 不含子孙）、`checkRelation`（v2.71.0）、`clickToSelect`（多选点任意节点选中）、`enableLeafClick`（v2.2.0）、`max` + `onExceed`。
- **回填展示**：`displayProp`（默认 `label`）、`displayRender(selected|item, idx)`、`separator`（默认 `/`）、`maxTagCount` + `showRestTagsPopover` + `restTagsPopoverProps`。
- **搜索**：`filterTreeNode`（默认对 label 做不区分大小写 includes）、`filterLeafOnly`（默认 true）、`filterSorter`（v2.28.0）、`filterRender`（v2.28.0）、`virtualizeInSearch`（v2.44.0）、**`remote`（v2.97.0，远程搜索，行为与 Select 的 remote 一致，仅触发 onSearch）**。
- **交互**：`showNext: 'click' | 'hover'`、`expandIcon`（v2.68.0）、`topSlot/bottomSlot`、`searchPosition: 'trigger' | 'custom'`（v2.54.0）、`triggerRender`。
- **异步**：`loadData(selectOptions) => Promise`（**不能与搜索同时使用**）。
- **Methods**：`close/open`（v2.30.0）、`focus/blur`（v2.34.0）、`search(value)`（v2.54.0）。

### 2.5 Typography 版式（基础）

**子组件体系**：`Title / Text / Paragraph / Numeral`。

- **Title**：`heading={1..6}`、`weight`（v2.34.0，`light/regular/medium/semibold/bold` 或数字）。
- **Text**：`type`（`primary/secondary/tertiary/quaternary/warning/danger/success`）、`size`（`normal/small/inherit`）、`strong/underline/delete/mark/code/disabled`、`link`（object 透传 `<a>`）、`icon`、`weight`（v2.34.0）。
- **Paragraph**：`spacing: 'normal' | 'extended'`。
- **Numeral**（v2.22.0）：`rule: 'text' | 'numbers' | 'bytes-decimal' | 'bytes-binary' | 'percentages' | 'exponential'`、`precision`、`truncate: 'ceil' | 'floor' | 'round'`、`parser(str)`；**递归遍历 Children 转换数字文本**（注意渲染层级）。
- **copyable**：`boolean | CopyableConfig`（`content/copyTip/icon/onCopy/successTip/render(copied, doCopy, configs)`，render v2.65.0）。
- **ellipsis**：`boolean | EllipsisConfig`（`rows/pos: 'end'|'middle'/expandable/collapsible/expandText/collapseText/suffix/showTooltip{type,opts,renderTooltip}/onExpand`）。
- **关键工程点**：截断有 **CSS 截断 vs JS 截断**两种策略——中间截断 / 可展开 / 有后缀 / 可复制时走 JS 截断，其余走 CSS 截断（性能更好）；强依赖 DOM 宽高，`display:none` 会失效，大量使用需注意 reflow。

### 2.6 Toast 提示（反馈类）

**命令式 API 模式（非声明式组件）**：

- **静态方法**：`Toast.info / success / warning / error(options | string)`，返回 `toastId`；`Toast.close(toastId)`；`Toast.destroyAll()`；`Toast.config(config)` 全局配置。
- **Options**：`content`、`icon`、`showClose`、`textMaxWidth`（默认 450）、`onClose`、`stack`（v2.42.0，堆叠 + Hover 展开）、`id`（更新同 id 内容）。
- **Config**：`top/bottom/left/right`、`zIndex`（默认 1010）、`theme: 'light' | 'normal'`（v2.54.0）、`duration`（默认 3s，0 不自动关）、`getPopupContainer`。
- **Context 消费**：`Toast.useToast()` 返回 `[toast, contextHolder]`，toast 渲染在 contextHolder 处，可读到所在位置的 Context。
- **多实例**：`ToastFactory.create(config)`（v1.23.0）创建不同 config 的 Toast。
- **A11y**：`role=alert`。

### 2.7 Grid 栅格（基础）

- **24 栅格**，`Row` + `Col`。
- **Row**：`gutter`（数字 / 对象 `{xs,sm,md,lg,xl,xxl}` / 数组 `[水平, 垂直]`，垂直间隔 v1.11.0）、`type: 'flex'`、`justify: start|end|center|space-around|space-between`、`align: top|middle|bottom`。
- **Col**：`span`（0 相当于 `display:none`）、`offset`、`order`（flex）、`push/pull`；响应式 `xs/sm/md/lg/xl/xxl`（可传数字或 `{span, offset}`）。
- **响应式断点**：`xs:(max-width:575px)`、`sm:(min-width:576px)`、`md:(min-width:768px)`、`lg:(min-width:992px)`、`xl:(min-width:1200px)`、`xxl:(min-width:1600px)`。
- 推荐间隔 `(16+8n)px`。

### 2.8 Layout 布局（基础）

- **五个容器**：`Layout`（可嵌套 `Header/Sider/Content/Footer` 或 `Layout` 本身）、`Header`、`Sider`、`Content`、`Footer`。
- **实现**：Flex 布局，**非现代浏览器不支持**；**不附带背景色/文本色/宽高**，需自行传 `style` 或 className。
- **Sider**：`breakpoint: string[]`（`xs/sm/md/lg/xl/xxl`）+ `onBreakpoint(screen, broken)`；`hasSider`（SSR 避免闪烁）。
- **A11y**（v2.3.0）：`aria-label`、`role` 可传。

---

## 三、Design Token 系统

### 3.1 分层与命名约定

Semi 的 Token 体系遵循 **基础色盘 → 功能色 → 语义化分层** 的层级，全部以 CSS Variable 形式挂载。核心命名规律：`--semi-{类别}-{语义}-{层级/状态}`。

**（1）基础色盘（base palette）**
- 基于品牌色动态生成，**包含 160 个颜色、16 个色相的梯度色盘**（`--semi-{色相}-{0..9}`，如 `--semi-blue-5`、`--semi-grey-0`、`--semi-violet-5`）。
- 可在 DSM 配置品牌色动态生成新色盘。
- 注意：`AI general` 系列颜色是用 `linear-gradient()` 实现的渐变，**只能作为 `background-image`/`background`，不能作为 `background-color`**。

**（2）功能色（functional colors）**
从基础色盘引用，命名 `--semi-color-{语义}[-{状态}]`：
- `primary / secondary / tertiary`（主/次/第三强调色）
- `info / success / warning / danger`（信息/成功/警示/危险）
- `ai-general / ai-purple / ai-background`（AI 场景色）
- 每个语义色含状态变体：`-hover`、`-active`、`-disabled`、`-light-default`、`-light-hover`、`-light-active`（浅色填充态）。
- `--semi-color-focus-border`（聚焦描边）。

**（3）文本 / 背景 / 填充 / 描边（分层语义色）**
- **文本 text**：`--semi-color-text-0`（最主要）→ `-1` → `-2` → `-3`（最次要），**四个层级**。
- **链接 link**：`--semi-color-link`、`-hover`、`-active`、`-visited`。
- **背景 bg**：`--semi-color-bg-0` ~ `-4`（多级背景，暗色下用背景区分前后层级）、`--semi-color-nav-bg`、`--semi-color-overlay-bg`。
- **填充 fill**：`--semi-color-fill-0/1/2`（用于容器背景不固定、对比度小的元素，如表单控件，避免「融于」背景）。
- **描边 border**：`--semi-color-border`。
- **禁用 disabled**：`--semi-color-disabled-text / -border / -bg / -fill`。
- **常量色 static**：`--semi-black`、`--semi-white`（不跟随主题/明暗切换）。
- **拟阴影色 shadow**：`--semi-color-shadow`（浅阴影，用 border 模拟的扁平阴影，主要用于 Table）。
- **高亮**：`--semi-color-highlight`、`--semi-color-highlight-bg`。
- **数据可视化**：`--semi-color-data-0` ~ `-19`（20 色）。

**（4）字体排版 typography**
- 字号：`--semi-font-size-*`；字重：`--semi-font-weight-*`；字体族：`--semi-font-family-*`。
- 默认英文字体 **Inter 需业务单独引入**（`@font-face` 声明，因字体略大影响首屏，Semi 不内置）。

**（5）圆角 radius**
- `--semi-border-radius-extra-small / small / medium / large / circle / full`。

**（6）阴影 shadow**
- `--semi-shadow-*`（层级越高越「近」）。

**（7）尺寸 size**
- 高度：`--semi-height-control-*`；描边：`$border-thickness`（SCSS 变量）；图标：`$width-icon`。

**（8）间距 spacing**
- `--semi-spacing-*`、`--semi-width-base`、`--semi-loose`（调整密集/紧凑程度）。

**（9）z-index**
- `--semi-z-*`（描述前后层级）。

**（10）动画 animation**
- 时长、缓动等动画 token。

**尚未支持**：段落行高（line height）、字间距（letter spacing）、媒体查询（media query）。

### 3.2 命名约定的两个关键点

1. **`--semi-` 前缀**：v2.0 起所有 CSS 变量加 `semi` 前缀（`--color-primary` → `--semi-color-primary`），目的是**微前端场景下避免与其他库的 CSS variable 命名冲突**（FAQ 明确解释）。
2. **色相命名**：`--semi-{amber|black|blue|cyan|green|grey|indigo|light|lime|orange|pink|purple|red|teal|violet|yellow|white}`（v1 无前缀，v2 加 `--semi-` 前缀）。

### 3.3 暗色模式实现机制

**核心机制（dark-mode 文档明确）**：

> "Semi 的暗色模式的切换是通过给 `body` 添加属性 `[theme-mode='dark']` 来实现的（**我们在 body 下同时挂载了两套色盘**）。"

即：
- **两套完整色盘**（亮色 + 暗色）同时挂载在 `body` 上。
- 切换时给 `body` 加/去 `theme-mode='dark'` 属性，CSS 选择器 `body[theme-mode='dark']` 下的变量生效，实现**运行时一键切换，无需重新加载**。

**切换代码**：

```js
const body = document.body;
if (body.hasAttribute('theme-mode')) {
    body.removeAttribute('theme-mode');          // 回到亮色
} else {
    body.setAttribute('theme-mode', 'dark');     // 进入暗色
}
```

**推荐 body 配置**（业务组件自动继承，自适应切换）：

```css
body {
    color: var(--semi-color-text-0);
    background-color: var(--semi-color-bg-0);
}
```

**跟随系统主题**：监听 `window.matchMedia('(prefers-color-scheme: dark)')`，`mql.addListener(matchMode)`，在回调里设置/移除 `theme-mode`。

**局部暗色/亮色（v2.0 原生支持）**：
- 在顶级元素加 `.semi-always-dark` 或 `.semi-always-light` 类，该子树内组件使用对应模式变量。
- **注意**：弹出层默认插入 body，局部模式对其不生效；若需生效，用 `getPopupContainer` 把弹出层插入到带该类名的元素内部。
- v1→v2 变化：由「添加 id `#semi-always-xxx`」改为「添加 class `.semi-always-xxx`」（id 语义上全局唯一，class 更规范）。

**为什么必须用 Semi 颜色变量**：tokens 文档强调「对于有暗色模式需求的平台，需要使用 Semi Design 的颜色变量才能实现一键切换明暗色的效果」——因为硬编码颜色不会跟随 `theme-mode` 切换。

**A11y 专用主题**：`@semi-bot/semi-theme-a11y` 在默认主题基础上**增加基础色盘对比度、加大字体 token 字号**。

---

## 四、生态 npm 包全景

Semi 是一个「组件库 + 设计系统工具链」的组合，npm 包按职责分为以下几类：

### 4.1 运行时组件包
| 包名 | 作用 |
|---|---|
| `@douyinfe/semi-ui` | **主组件库**（React），94 个组件。适用于 React < v19；发布的是 esModule 源码，**天然支持 tree shaking**（组件 + 样式都按需打包，无需额外配置）。 |
| `@douyinfe/semi-ui-19` | **React 19 专用包**（旧方案）。新方案已统一：React 19 用户使用 `@douyinfe/semi-ui` + 导入 `@douyinfe/semi-ui/react19-adapter`，无需再装 `semi-ui-19`（官方提供迁移指引）。 |
| `@douyinfe/semi-icons` | **图标库**（`IconHome` 等具名导出，v2 起不再支持 `<Icon type="xxx" />` 字符串方式）。UMD 全局变量 `SemiIcons`。 |
| `@douyinfe/semi-illustrations` | **插画库**（`IllustrationConstruction` 等，统一 200×200px）。UMD 全局变量 `SemiIllustrations`。 |
| `@douyinfe/semi-foundation` | **框架无关的逻辑层**（Foundation + Adapter 契约 + 样式 .scss），MIT 开源，可跨框架复用。 |

### 4.2 主题包
| 包名 | 作用 |
|---|---|
| `semi-theme-*` / `@semi-bot/semi-theme-*` | **DSM 生成的定制主题包**，一键发布到 npm（如 `@semi-bot/semi-theme-doucreator` 抖音创作服务平台主题、`@semi-bot/semi-theme-a11y` 无障碍主题）。V1 主题包与 V2 **不兼容**，需重新发布。 |

### 4.3 构建工具插件（编译时定制）
| 包名 | 作用 |
|---|---|
| `@douyinfe/semi-webpack-plugin` | Webpack 插件：接入主题包（`theme`）、本地 scss（`include`）、变量覆盖（`variables`）、替换类名前缀（`prefixCls`）、**CSS Layer（`cssLayer`，Tailwind 共存必需，≥2.59.0）**、**Web Components 样式注入（`webComponentPath`，≥2.59.0）**。 |
| `@douyinfe/semi-vite-plugin` | Vite 插件（`semiTheming(...)`）：同样支持 theme/include/variables/prefixCls，另支持 `cssLayer`、`omitCss`（注释掉 semi 包内 .css 引入，适用于 Next.js 等禁止从 node_modules 引入全局 CSS 的场景）。 |
| `@douyinfe/semi-rspack-plugin` | Rspack 插件（`SemiRspackPlugin`）：支持 `cssLayer`、`webComponentPath` 等，用法与 webpack 插件对齐。 |
| `@douyinfe/semi-next` | **Next.js 专用插件**：移除组件默认的 import CSS 语句，配合 `transpilePackages` 或在 globals.css 全量引入 CSS。Next.js < 13.1 或需定制主题时使用。 |

### 4.4 迁移与规范工具
| 包名 | 作用 |
|---|---|
| `@ies/semi-codemod-v2`（`semi-codemod-v2`） | **v1→v2 自动迁移 CLI**，基于 AST 自动修改 breaking change，号称覆盖 90% 迁移；支持 `--dry`（仅输出）/`--force`（忽略 git 状态）/`--verbose`；无法自动改的抛 warning 并写入 `semi-codemod-log.log`。 |
| `@ies/stylelint-semi`（`stylelint-semi`） | **Stylelint 插件**，自动把 1.x CSS 变量迁移到 2.x（`--amber-0` → `--semi-amber-0`），规则 `semi/css-token-migrate`，支持 scss/tsx/jsx 内联 style。 |

### 4.5 设计侧（DSM 生态）
| 名称 | 作用 |
|---|---|
| **Semi DSM**（Design System Manager，`semi.design/dsm`） | 可视化主题编辑器：全局 + 组件级样式定制，色盘/圆角/字体/描边/阴影编辑，**与 Figma 双向实时同步**，一键发布 npm 主题包。 |
| **Semi Toolbox**（Figma 插件） | 内容填充、表格生成、数据可视化生成、主题同步。 |
| **Semi Figma Plugin / D2C** | 设计稿转代码（Figma DevMode / OpenApi / NodeSdk 三种调用形态）。 |
| **Semi Design UI Kit** | Figma 组件库（社区版 / ByteDance 版）。 |

**DSM 的核心主张**：通过 **3000+ Design Token** 的深度定制，把 `Semi Design` 适配为 `Any Design`。

---

## 五、「如何用 Semi 构建应用」整合指南

### 5.1 安装

```bash
npm i @douyinfe/semi-ui        # 或 yarn add / pnpm add
```

### 5.2 导入模式

```jsx
import { Button, Toast } from '@douyinfe/semi-ui';
import { IconHome } from '@douyinfe/semi-icons';
import { IllustrationConstruction } from '@douyinfe/semi-illustrations';
```

- Webpack / Rspack / CRA / Vite 项目**无需任何编译配置**，构建时按需打包（tree shaking 天然生效）。
- 推荐引入 `reset.css` 重置浏览器默认样式。
- 若需 `prefixCls` / 主题 / CSS Layer 等**编译时定制**，官方推荐用 Webpack 或 Rspack/Rsbuild。

### 5.3 主题 / 暗色模式设置

```js
// 切换暗色
document.body.setAttribute('theme-mode', 'dark');   // 亮色则 removeAttribute('theme-mode')
```

```css
/* 业务样式一律使用 Semi Token */
body { color: var(--semi-color-text-0); background-color: var(--semi-color-bg-0); }
```

- 定制主题：DSM 生成 npm 主题包 → 用构建插件接入（`theme` 字段）；组件级变量改动需 `theme: { name, include: '~包名/scss/local.scss' }`。
- 主题接入优先级（低→高）：**npm 主题包 < 本地 Scss 文件 < 插件参数 `variables` 覆盖**。
- 局部明暗：`.semi-always-dark` / `.semi-always-light` + `getPopupContainer`。

### 5.4 i18n 设置

- 使用 `LocaleProvider`（文档口径 **50+ 种语言**，Introduction 口径 **20+ 语言**，覆盖简/繁中、英、日、韩、葡等）。
- 语言包路径（v2）：`@douyinfe/semi-ui/lib/es/locale/source/{en_GB,...}`。
- 日期时间组件提供**全球时区支持**；**全部组件自动适配阿拉伯文 RTL 布局**。

### 5.5 RTL 支持

- 通过 `ConfigProvider` 的 `direction` 全局下发（Table 门面里 `this.props.direction ?? this.context.direction` 即证据）。
- Foundation 工具层提供 `getRTLAlign/getRTLFlexAlign` 做对齐反转（框架无关）。
- 样式层有独立的 `rtl.scss`。

### 5.6 Form + Table 模式

**Form**：`Form` 提供受控表单管理，`Form.Field` 包裹控件，`Form.Upload` 中为避免与 Field 的 `props.name` 冲突，Upload 侧用 `fileName`。`Form.Label` 替代 v1 的独立 Label 导出。

**Table 模式**（来自 `interface.ts`）：
- `columns: ColumnProps[]` + `dataSource: RecordType[]` + `rowKey`（默认 `'key'`）。
- 列能力：`sorter`（+`sortOrder/defaultSortOrder`）、`filters/onFilter/filterDropdown/renderFilterDropdown/filterMultiple/filterConfirmMode: 'immediate'|'confirm'`、`fixed: false|true|'left'|'right'`、`ellipsis`、`render(text, record, index, options)`、`useFullRender`、`shouldCellUpdate`（性能自控）。
- 行选择：`rowSelection: RowSelectionProps | boolean`（`selectedRowKeys/onChange/onSelect/onSelectAll/getCheckboxProps/checkRelation: 'related'|'unRelated'/renderCell`）。
- 展开：`expandedRowRender`、`expandRowByClick`、`rowExpandable`、`expandIcon`、`defaultExpandAllRows`。
- 大数据：`virtualized`（基于 `react-window`，`itemSize/onScroll`）、`scroll: { x, y, scrollToFirstRowOnChange }`、`sticky`。
- 组合组件：`Table.Column`（`Table.Column` 静态挂载）、`ResizableTable`（`resizable`）。
- `onChange({ pagination, filters, sorter, extra })` 统一变更回调。

### 5.7 React 19 适配（重要）

- 用**同一个包** `@douyinfe/semi-ui`，在**入口文件最顶部**导入 adapter：

```jsx
// main.tsx —— 必须在任何 Semi 组件之前
import '@douyinfe/semi-ui/react19-adapter';
import ReactDOM from 'react-dom/client';
ReactDOM.createRoot(document.getElementById('root')!).render(<App />);
```

- 原因：React 19 移除了 `ReactDOM.render` 和 `ReactDOM.findDOMNode`。Semi 用 **adapter 模式**隔离版本差异，adapter 只做一件事：`semiGlobal.config.createRoot = createRoot`。
- 受影响组件：`Modal.info/success/error/warning/confirm`、`Toast.*`、`Notification.*`（依赖 `ReactDOM.render`）；`Tooltip` 及 `Popover/PopConfirm/Dropdown`（依赖 `findDOMNode`）。
- **Tooltip 子元素为类组件时**需用 DOM 元素包裹（函数组件 + `forwardRef` 或原生 DOM 不受影响）。
- 忘记导入 adapter 会报：`[Semi UI] createRoot is not available...`。
- 版本矩阵：React 16/17/18 **无需 adapter**；仅 React 19 需要。

### 5.8 Tailwind 共存（官方方案）

**问题**：Tailwind 的 Preflight 会重置浏览器样式，与 Semi 样式互相覆盖，取决于引入顺序会出现「原子类失效」或「Semi 样式被覆盖」。

**解决（CSS Layer）**：
1. 开启 Semi 插件（≥2.59.0）并设置 `cssLayer: true`（webpack/rspack/vite）。
2. 配置 Layer 顺序（关键）：
   - Tailwind v4：建 `semi-layer.css` 内容 `@layer theme, base, semi, utilities;`，**在入口最顶部最先 import**。
   - Tailwind v3：把 `@tailwind base/components/utilities` 改为包裹在 `@layer tailwind-base,semi,tailwind-components,tailwind-utils;` 中。
3. 效果：Preflight（base）优先级最低 → Semi 次之 → 用户原子类最高。
4. **可选**：把 Semi Token 映射为 Tailwind 主题（v3 配 `tailwind.config.js` colors；v4 用 `@theme` + body 覆盖），即可用 `text-semi-color-text-0`、`bg-semi-color-primary`、`rounded-semi-border-radius-small` 等原子类。
- 注意：CSS Layer 要求 Chromium > 99，低版本需 Polyfill。

### 5.9 顶部坑位清单（Gotchas）

1. **`defaultValue/defaultXXX` 只消费一次**（挂载时），异步更新不生效——改用受控 `value` 或换 `key` 强制重挂载。
2. **v1→v2 是 breaking change**：包名 `@ies`→`@douyinfe`、CSS 变量加 `--semi-` 前缀、Icon 不再支持 string、`Upload dragable`→`draggable`、`Tree onRightClick`→`onContextMenu`、`Tooltip` 移除 `disabled`、Table 的 `defaultExpandAllRows`→`expandAllRows` 等。
3. **Upload 的 `uid` 必须唯一**，`fileList` 受控时需回传**新数组对象**。
4. **`Form.Upload` 用 `fileName` 而非 `name`**。
5. **date-fns 版本冲突**：项目里若被别的包（大概率 1.x）引入 date-fns，会导致 `can't resolve date-fns/esm/_libs/...`，需手动 `npm install date-fns date-fns-tz`（2.x）。
6. **`@types/react` v18 双版本**会导致 `children` 类型报错，需锁版本（Issue 793）。
7. **暗色模式必须用 Semi 颜色变量**才能跟随切换。
8. **局部明暗对弹出层不生效**，需 `getPopupContainer`。
9. **Tree/Cascader 拖拽与虚拟化不兼容**；Cascader `loadData` 与搜索不能同用。
10. **Next.js** 需 `transpilePackages`（≥13.1）或用 `@douyinfe/semi-next`，且不支持按需引入 CSS（需全量 `semi.min.css`）。
11. **Semi 不依赖任何第三方样式库**，不用 Tailwind 也能跑；用了 Tailwind 才需按 5.8 配置。
12. 自定义滚动条：最外层加 `.semi-light-scrollbar`（仅 webkit，用了通配符有性能开销）。

---

## 六、与 Ant Design / Arco Design 的架构与哲学对比

> 说明：以下基于 Semi 官方文档**明确声称**的内容整理，Ant/Arco 的对应特性为业界公开常识，此处聚焦「Semi 视角的差异点」，不对竞品细节做超出文档的断言。

### 6.1 架构：F/A 分层 vs 传统「组件即实现」

| 维度 | Semi Design | Ant Design / Arco Design |
|---|---|---|
| **逻辑/视图分层** | **明确 F/A 分层**：`semi-foundation`（框架无关逻辑）+ `semi-ui`（React Adapter），逻辑可跨框架复用 | 组件通常把逻辑与 React 渲染写在一起（Ant 的 rc-* 系列是「无样式逻辑组件」，可算部分类似，但不是官方强调的跨框架 Foundation/Adapter 契约） |
| **跨框架能力** | 官方将「仅重写 Adapter 即可复用 Foundation」作为**核心卖点**，Foundation 层 MIT 独立开源 | Ant/Arco 主要为 React 服务（Arco 另有 Vue 版，但为独立实现而非共享 Foundation） |
| **Adapter 作为显式接口** | `TableAdapter/BodyAdapter` 等 TS interface 是显式契约 | 无此概念 |
| **React 19 兼容策略** | 用 adapter 模式注入 `createRoot`，同一包兼容 16–19 | 各自通过版本升级/新包适配 |

**Semi 官方明确差异点**（Introduction）："F/A 分层设计…这使得我们可以通过仅重新实现适配器来跨框架重用 Foundation 代码…快速打造不同平台上的通用组件库。"

### 6.2 设计系统与主题化：DSM vs ConfigProvider 主题

| 维度 | Semi Design | Ant Design / Arco |
|---|---|---|
| **主题化平台** | **DSM（Design System Manager）**：可视化编辑 + 全局/组件级定制 + **Figma 双向实时同步** + 一键发布 npm 主题包 | Ant v5 用 Design Token + ConfigProvider + 算法（较工程化，无同等「设计工具双向同步平台」叙事）；Arco 用 CSS 变量 + less 变量 |
| **Token 数量** | 声称 **3000+ Design Token**，可深度定制至「Any Design」 | Ant v5 有完整 Token 体系（seed/map/alias） |
| **设计-代码同步** | DSM 是**设计变量在 Web 与 Figma 双向实时同步**的官方平台 | 无同等定位的官方双向同步平台 |
| **主题分发** | 主题即 **npm 包**，构建插件一键接入 | Ant 主题多为代码内 ConfigProvider 配置 |

**Semi 官方明确差异点**："DSM 还支持从线上到设计工具的实时同步——Design Token 可以同时在工程项目与 Figma 中进行消费。"

### 6.3 设计稿转代码（D2C）

- Semi 有**官方 D2C 方案**（Figma 插件 + OpenApi + NodeSdk），并明确宣称与业界路线的差异：
  - **vs Image to Code**（含 GPT-4V 多模态）：Semi 认为 Image to Code「对相似元素识别不佳（Select 与 TreeSelect 可能混淆），像素级还原度难优化，验收成本高」。
  - **vs 其他 Figma to Code**：Semi 强调「**我们本身亦是设计系统的维护者**」，能**原生支持 Design System 组件级转码识别**，且与 Figma Variant 通过 Code2Design 打通。
  - **D2C + AI**：结合 Figma To Code（结构精准）+ 多模态大模型改写（智能子组件拆分、列表 map render、className 语义化、jsx→tsx 类型补充），官方 slogan「D2C + AI = 🚀 Pixel Perfect + 🔩 高可维护代码」，并提到内部 Quality 模式集成 **Doubao / Deepseek**。
- 已实现 **80% 基础组件覆盖**；semi.design 官网本身即用该方案开发。

**Semi 官方明确差异点**：这是 Semi 相对 Ant/Arco 在文档中**最突出强调的差异化能力**。

### 6.4 无障碍（A11y）

- Semi：提供**专用 A11y 主题包** `@semi-bot/semi-theme-a11y`（提高对比度 + 加大字号）；组件文档逐组件给出 ARIA 支持说明（如 Tree 的 `role=tree/treeitem`、DatePicker 的 `role=grid/gridcell`、Toast 的 `role=alert`）；给出 WCAG 对比度实践（文本 4.5:1、大字 3:1、状态色 3:1）。
- Semi 也**坦承现状**：尚未在所有组件提供完备键盘与焦点无障碍（A11y Issue #205）。
- 差异点：**「无障碍专用主题包」**是 Semi 的鲜明特色（把对比度/字号做成可一键切换的主题，而非仅文档规范）。

### 6.5 工程化哲学

| 维度 | Semi 的明确主张 |
|---|---|
| **样式方案** | 基于 **Scss + CSS Variable**，**刻意不用 CSS Module**——「希望有固定的 className，为业务方保留修改/覆盖 Semi 样式的能力」。 |
| **按需加载** | 发布 **esModule 源码**，天然 tree shaking，**无需 babel-plugin-import 之类插件**。 |
| **微前端友好** | v2 给所有 CSS 变量加 `--semi-` 前缀，专门解决多组件库共存命名冲突。 |
| **v2 重构** | 用 **TypeScript 重写**，带来更好 TS 体验与多框架迁移质量保障。 |
| **默认 vs 自定义** | 核心原则：「**坚守优质且稳定的默认基础（不变），并在需要时充分开放自定义的灵活度（多变）**」。 |
| **不改用户规范** | 「Semi 从未尝试约束用户，固化所谓的『统一规范』，而是充分进行模块化解耦」。 |

### 6.6 组件丰富度与形态

- Semi：**94 个组件**（含 AI 组件：`AIIcon/AIButton/AITag/AIFloatButton/AIChatInput/AIChatDialogue`；Plus 组件：`Markdown 渲染器/Lottie/Chat/HotKeys/DragMove/JsonViewer/AudioPlayer/VideoPlayer/VChart` 等）。**「AI 组件」与「Plus 组件」两个分类是 Semi 的显著特色**，反映了抖音/字节业务对 AI 场景的重视。
- Semi **无移动端组件计划**（FAQ 明确），聚焦桌面端中后台。
- 三者的共同点：都面向中后台、都有完善的设计语言与组件规范；差异主要在**架构抽象程度（F/A）、设计系统工具链（DSM）、D2C、跨框架与微前端适配**上，Semi 的叙事更偏「设计系统 + 工程化基建」。

---

## 七、本项目落地要点（漫剧工作流）

> 把上面的通用结论映射到 `E:\漫剧工作流` 这个具体项目。以下为落地口径，开发时以本节为准。

### 7.1 React 版本与包选择

- 本项目前端为 **React 18（不是 19）**。
- ⇒ **不需要** `react19-adapter`，也**不要**引入 `@douyinfe/semi-ui-19`；直接用 `@douyinfe/semi-ui` 即可，零额外配置（React 16/17/18 均无需 adapter）。
- 理由：`react19-adapter` 仅用于注入 React 19 的 `createRoot`；在 React 18 下 Semi 会自动检测并使用内置 `createRoot`，导入 adapter 也无副作用，但没有必要。

### 7.2 经典左右分栏骨架

- 使用 `Layout` + `Layout.Header` / `Layout.Sider` / `Layout.Content`（必要时 `Layout.Footer`）。
- 侧边导航用 `Nav`，**折叠用 `footer={{ collapseButton: true }}`**。
- 注意：`Layout` **不附带背景色/文本色/宽高**，需自行传 `style` 或 className，并用 `--semi-*` token 上色。

```jsx
import { Layout, Nav } from '@douyinfe/semi-ui';
const { Header, Sider, Content } = Layout;

<Layout>
  <Header style={{ backgroundColor: 'var(--semi-color-bg-1)' }}>{/* 顶栏 */}</Header>
  <Layout>
    <Sider style={{ backgroundColor: 'var(--semi-color-bg-1)' }}>
      <Nav
        defaultSelectedKeys={['Home']}
        items={[/* { itemKey, text, icon } */]}
        footer={{ collapseButton: true }}
      />
    </Sider>
    <Content style={{ backgroundColor: 'var(--semi-color-bg-0)' }}>{/* 内容区 */}</Content>
  </Layout>
</Layout>
```

### 7.3 4 套皮肤落地方式（浅色 / 深色 / 护眼米黄 / 青瓷）

本项目的 4 套皮肤按「Semi 原生能力」与「Token 覆盖」两类实现：

| 皮肤 | 实现方式 |
|---|---|
| **light（浅色）** | 移除 `body` 上的 `theme-mode`（Semi 默认亮色色盘）。 |
| **dark（深色）** | `document.body.setAttribute('theme-mode', 'dark')`（走 Semi 内置暗色色盘）。 |
| **sepia（护眼米黄）** | 用 `--semi-*` token 覆盖 + 在根节点加 `[data-skin='sepia']` 属性选择器。 |
| **celadon（青瓷）** | 用 `--semi-*` token 覆盖 + 在根节点加 `[data-skin='celadon']` 属性选择器。 |

约定：
- `light` / `dark` 完全复用 Semi 双色盘机制（`body[theme-mode='dark']`）。
- `sepia` / `celadon` 是**自定义皮肤**，通过 `[data-skin='sepia']` / `[data-skin='celadon']` 作用域覆盖关键 `--semi-*` token（至少覆盖 `--semi-color-bg-*`、`--semi-color-text-*`、`--semi-color-border`、`--semi-color-fill-*`、`--semi-color-primary*` 等），使 Semi 组件在自定义皮肤下自动换色。
- 皮肤属性建议挂在 `html` 或 `body`（与 `theme-mode` 同一层级），保证所有组件与弹出层都能继承。

### 7.4 ⚠️ 首帧防白闪（本项目历史踩过的坑）

- **首帧必须用内联脚本处理，防止白闪（FOUC / flash）**。
- 做法：在 `index.html` 的 `<head>` 里、**任何样式与 Semi 组件之前**，放一段同步内联 `<script>`，在浏览器首帧绘制前就从 `localStorage` 读出用户上次的皮肤并同步设置 `body[theme-mode]` / `[data-skin]`，避免「先渲染默认亮色再切到目标皮肤」的白屏闪烁。
- 该逻辑必须在首帧前同步执行（不能放在 React 挂载后的 `useEffect` 里），否则一定会闪。

```html
<!-- index.html <head> 内，尽量靠前 -->
<script>
  (function () {
    try {
      var skin = localStorage.getItem('skin') || 'light';   // light | dark | sepia | celadon
      var body = document.body || document.documentElement;
      if (skin === 'dark') {
        body.setAttribute('theme-mode', 'dark');
      } else if (skin === 'sepia' || skin === 'celadon') {
        body.setAttribute('data-skin', skin);
      }
    } catch (e) {}
  })();
</script>
```

### 7.5 ⚠️ 禁止硬编码颜色（本项目历史真缺陷）

- **禁止在任何地方硬编码颜色**（如 `#fff`、`white`、`rgba(255,255,255,...)`、`#f5f5f5` 等）。
- **必须使用 `--semi-*` token**。
- 原因：硬编码的浅色背景/文字在深色皮肤下会变成「**白底白字**」——这是本项目历史上出现过的真实缺陷。
- 对照表（常用）：
  - 页面/容器背景 → `--semi-color-bg-0` / `--semi-color-bg-1` / `--semi-color-bg-2`
  - 主要文字 → `--semi-color-text-0`；次要 → `--semi-color-text-1/2/3`
  - 描边 → `--semi-color-border`
  - 填充/表单控件底 → `--semi-color-fill-0/1/2`
  - 主色 → `--semi-color-primary`（及 `-hover/-active/-light-*`）
  - 遮罩 → `--semi-color-overlay-bg`

### 7.6 分镜工作台组件映射

| 场景 | Semi 组件 |
|---|---|
| 卡片网格（分镜/镜头卡片） | `Card` |
| 抽屉编辑（分镜详情编辑） | `SideSheet` |
| 设置表单 | `Form` + `Form.Section` |
| 列表 / 数据表格 | `Table` |
| 状态标识 | `Tag` / `Badge` |
| 反馈提示 | `Toast` / `Banner` |
| 加载占位 | `Skeleton` |
| 进度展示 | `Progress` |
| 拖拽排序 | `@dnd-kit/core`（第三方，非 Semi 内置） |

### 7.7 Tailwind 共存（若使用）

- 若本项目使用 Tailwind，**必须按 `cssLayer` 方案排优先级**（见 5.8 节）：
  - 开启 Semi 插件（≥2.59.0）并设置 `cssLayer: true`；
  - Tailwind v4：建 `semi-layer.css`（`@layer theme, base, semi, utilities;`）并在入口**最顶部最先 import**；Tailwind v3：把 `@tailwind base/components/utilities` 包裹进 `@layer tailwind-base,semi,tailwind-components,tailwind-utils;`。
  - 否则会出现「原子类失效」或「Semi 样式被 Preflight 覆盖」。
- 可选：把 Semi Token 映射为 Tailwind 主题，用 `text-semi-color-text-0` 等原子类，进一步减少硬编码颜色。

---

## 八、结论速览

1. **F/A 分层是 Semi 最核心的工程资产**：Foundation 纯逻辑 + Adapter 显式接口，`cssClasses/strings/numbers` 常量单一来源同时驱动 JS/PropTypes/TS，样式 .scss 也放在 Foundation 包内一起复用，从而实现「换框架只换 Adapter」。
2. **常量模式（`BASE_CLASS_PREFIX='semi'` → `cssClasses.PREFIX`）** 是 prefixCls 定制、类名一致性的根。
3. **Token 体系**：基础色盘（160 色/16 色相）→ 功能色（primary/secondary/tertiary/info/success/warning/danger/ai）→ 语义分层（text 0–3 / bg 0–4 / fill 0–2 / border / disabled / static / shadow / data 0–19）→ 排版/圆角/阴影/尺寸/间距/z-index/动画；**暗色 = body 挂两套色盘 + `[theme-mode='dark']` 切换**，支持局部明暗与跟随系统。
4. **生态包**：运行时（`semi-ui`/`semi-ui-19`/`semi-icons`/`semi-illustrations`/`semi-foundation`）+ 主题包（`semi-theme-*`）+ 构建插件（webpack/vite/rspack/next）+ 迁移工具（`semi-codemod-v2`/`stylelint-semi`）+ 设计侧（DSM/Toolbox/D2C/UI Kit）。
5. **上手要点**：直接 import 即按需打包；主题/暗色用 Token + `theme-mode`；React 19 必须顶部导入 `react19-adapter`；Tailwind 用 `cssLayer` 排序；Next.js 用 `transpilePackages`/`semi-next`。
6. **差异化**：F/A 跨框架、DSM 双向同步、D2C+AI、A11y 专用主题、微前端前缀隔离、Scss+CSS Variable 而非 CSS Module——这些是 Semi 文档中明确主张的独特价值。
7. **本项目（漫剧工作流）要点**：React 18 ⇒ 无需 adapter；`Layout`+`Nav` 搭骨架；4 皮肤 = `light`/`dark` 走 `theme-mode`、`sepia`/`celadon` 走 token 覆盖 + `[data-skin]`；**首帧内联脚本防白闪**；**禁止硬编码颜色，一律 `--semi-*`**；分镜工作台按 `Card/SideSheet/Form/Table/Tag/Badge/Toast/Banner/Skeleton/Progress` 映射，拖拽用 `@dnd-kit/core`。

---

### 附：本次未能完成的部分（诚实说明）

- `@douyinfe/semi-foundation/button/foundation.ts` 与 `@douyinfe/semi-ui/_utils/index.ts` 的读取多次因 MCP 请求超时失败；Button 的 F/A 示例已用 `button/constants.ts`（完整 20 行）、`semi-ui/button/index.tsx`（完整 44 行，展示 `hasIcon/isLoading` 分流 `IconButton` 与 `BaseButton`）、`Button.tsx` 的 `render()`（完整，展示 `classNames(prefixCls, {...})` 如何消费常量）作为替代证据，F/A 分层的完整链路则以 Table 为主范例（材料最充分）。若需要，可稍后重试拉取 button foundation 补齐。
