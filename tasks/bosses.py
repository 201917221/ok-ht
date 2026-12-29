"""可扩展的世界 Boss 注册表。

``BOSSES`` 的顺序必须与游戏内“世界BOSS”页面底部横向列表从左到右的顺序一致。
当前列表是在 2560x1440 的游戏窗口中逐段滑动核对得到的。

新增 Boss 时：
1. 在 ``BOSSES`` 的游戏实际顺序位置追加一个 ``BossDefinition``；
2. 在 ``ok_templates/`` 中保留一张能看到该 Boss 名称标签的完整截图，并用
   ``CocoTemplateStore`` 给标题区域添加 ``boss_card_<key>`` 标注；
3. 运行 ``tools/export_templates.py`` 重新生成 ``assets/templates/``。

任务只依赖 Bottom Boss 名称模板来滚动查找，不依赖固定的 Boss 数量或下标。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class BossDefinition:
    key: str
    display_name: str
    # 神临落点默认面朝Boss；少数Boss镜头朝向不同，开战前先做专项转向。
    # 目前仅玛格玛实机确认需要：抵达后Boss在角色左侧约90°。
    turn_left_before_approach: bool = False

    @property
    def template_name(self) -> str:
        return f"boss_card_{self.key}"


BOSSES = (
    BossDefinition("luobeilag", "罗贝拉格"),
    BossDefinition("apophis", "阿波菲斯"),
    BossDefinition("jidong_jijia", "急冻机甲"),
    BossDefinition("suobeike", "索贝克"),
    BossDefinition("babaluosa", "巴巴罗萨"),
    BossDefinition("luqiya", "露琪亚"),
    BossDefinition("lundier", "伦迪尔"),
    BossDefinition("magema", "玛格玛", turn_left_before_approach=True),
    BossDefinition("abisi_yiwa", "阿比斯-伊娃"),
    BossDefinition("jinghe_zhongti", "晶核重蹄-科尔顿"),
    BossDefinition("abisi_haila", "阿比斯-海拉"),
    BossDefinition("abisi_siqila", "阿比斯-丝奇拉"),
    BossDefinition("abisi_habola", "阿比斯-哈伯拉"),
    BossDefinition("abisi_nakeya", "阿比斯-纳克亚"),
    BossDefinition("zhuyan", "朱厌"),
    BossDefinition("mingchang_xuanya", "暝伥·玄鸦"),
    BossDefinition("huiming_taotie", "晦暝·饕餮"),
    BossDefinition("huiming_chajiao", "晦暝·姹鲛"),
    BossDefinition("huiming_xingtian", "晦暝·刑天"),
    BossDefinition("feilian", "飞廉"),
    BossDefinition("yingzhao", "英招"),
    BossDefinition("zhendianqiu_alpha", "阵点球α-实验型"),
    BossDefinition("huanxie", "幻蝎"),
    BossDefinition("diyu_mount", "地驭"),
    BossDefinition("hanweizhe_zhongpao", "捍卫者-重炮型"),
    BossDefinition("quanjue_zhiyan", "全觉之眼"),
    BossDefinition("huanghouchong", "皇后虫"),
    BossDefinition("zaie_5", "灾厄5号"),
    BossDefinition("liebao_3_xianfeng", "猎豹3-先锋"),
    BossDefinition("shenen_tiewei", "神恩铁卫"),
    BossDefinition("gangzhong_zhinai", "缸中之脑"),
    BossDefinition("weilierduo_gamma", "维里尔多-γ"),
    BossDefinition("diyu_butterfly", "地狱幽蝶"),
)

BOSS_NAMES = tuple(boss.display_name for boss in BOSSES)
BOSS_BY_NAME = {boss.display_name: boss for boss in BOSSES}
BOSS_BY_KEY = {boss.key: boss for boss in BOSSES}
DEFAULT_BOSS_NAME = BOSS_BY_KEY["liebao_3_xianfeng"].display_name
ANCHOR_BOSS = BOSSES[0]

# 每日UP轮换会改变同一张Boss卡片的配色/边框，但名称文字不变。
# 每个Boss仍以 ``boss_card_<key>`` 为主模板，这里登记额外的普通/UP外观模板。
# 罗贝拉格、暝伥·玄鸦的主模板是真实金色UP捕获，因此额外登记真实普通蓝卡片；
# 阿波菲斯、晦暝·饕餮的 _up 是实机捕获；其余29个Boss的 _up 由
# tools/synthesize_up_variants.py依据真实普通模板和实际UP样式合成
# （阿波菲斯实机金卡留出验证约0.987相关度）。
BOSS_TEMPLATE_VARIANTS = {
    boss.key: (
        ("boss_card_luobeilag_regular",)
        if boss.key == "luobeilag"
        else ("boss_card_mingchang_xuanya_regular",)
        if boss.key == "mingchang_xuanya"
        else (f"{boss.template_name}_up",)
    )
    for boss in BOSSES
}


def boss_card_templates(boss: BossDefinition) -> tuple[str, ...]:
    """返回查找该Boss时应依次尝试的全部名称模板。"""
    return (boss.template_name, *BOSS_TEMPLATE_VARIANTS.get(boss.key, ()))


# 列表最左端（最右端）的固定布局在 2560x1440 捕获坐标系中的位置。
ANCHOR_LABEL_BOX = (143, 1084, 280, 52)
ANCHOR_CLICK_POINT = (283, 1250)
