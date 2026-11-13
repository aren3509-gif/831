"""生成两份新课堂传导卡，不改历史PNG；不写课堂运行账。"""
from pathlib import Path
import argparse
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.font_manager import FontProperties

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--out-dir',type=Path,required=True);args=ap.parse_args()
    args.out_dir.mkdir(parents=True,exist_ok=True)
    font=FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
    for regime,color in [('浮动','#1f5a86'),('固定','#087762')]:
        fig=plt.figure(figsize=(6.4,9.6),dpi=150);fig.patch.set_facecolor('white')
        ax=fig.add_axes([0,0,1,1]);ax.set_axis_off()
        def text(x,y,s,size=13,c='#23384a',weight='normal'):
            ax.text(x,y,s,fontsize=size,color=c,va='top',ha='left',fontproperties=font,fontweight=weight,linespacing=1.5)
        def math(y,s):text(.09,y,'$'+s+'$',size=18,c=color)
        text(.06,.965,'世界利率上升',size=21,c=color,weight='bold')
        text(.06,.915,regime+'汇率：先找制度固定的量',size=16,c=color)
        text(.06,.86,'本外价格均为正且固定；财政支出与税收不变。\n小国资本完全流动，本国利率等于世界利率。\n汇率 e>0 表示一单位本币可换的外币量。\n净出口只依赖实际汇率；以下为局部变化。',size=11)
        text(.06,.759,'c 为边际消费倾向，0<c<1；利率升高使投资减少；\n收入升高增加持币需求，利率升高减少持币需求；\n净出口随 e 上升而减少。',size=10.5)
        ax.add_patch(FancyBboxPatch((.055,.115),.89,.53,boxstyle='round,pad=0.012',linewidth=1.4,edgecolor=color,facecolor='#f5f8fa'))
        if regime=='浮动':
            text(.09,.618,'实际货币量给定，利率上升减少持币需求。',size=11.2,c=color)
            math(.565,r'dY=-\frac{L_r}{L_Y}\,dr^*>0')
            text(.09,.49,'收入提高使货币市场重新平衡。',size=11.2,c=color)
            math(.438,r'dNX=(1-c)dY-I_r\,dr^*>0')
            text(.09,.363,'净出口增加补足投资减少，并支持更高产出。',size=11.2,c=color)
            math(.311,r'de=\frac{dNX}{NX_e}<0')
            text(.09,.237,'e 下降即本币贬值，促进净出口。',size=11.2,c=color)
            text(.09,.174,'结果：收入升，汇率降，贸易余额升。',size=12,c=color,weight='bold')
        else:
            text(.09,.618,'汇率与价格给定，原净出口函数不移动。',size=11.2,c=color)
            math(.565,r'de=0,\qquad dNX=0')
            text(.09,.49,'利率提高压低投资，商品需求与收入下降。',size=11.2,c=color)
            math(.438,r'dY=\frac{I_r}{1-c}\,dr^*<0')
            text(.09,.363,'守住汇率时，央行必须让货币供给适应。',size=11.2,c=color)
            math(.311,r'd\left(\frac{M}{P}\right)=L_YdY+L_rdr^*<0')
            text(.09,.237,'两项都为负，因此收缩货币供给。',size=11.2,c=color)
            text(.09,.174,'结果：收入降，汇率与贸易余额不变。',size=12,c=color,weight='bold')
        text(.06,.078,'本卡展示方程与传导方向，不是坐标曲线图。\n更换汇率报价、净出口函数或制度固定量时须重算。',size=10)
        fig.savefig(args.out_dir/f'世界利率上升-{regime}.png',dpi=150,facecolor='white');plt.close(fig)

if __name__=='__main__':main()
