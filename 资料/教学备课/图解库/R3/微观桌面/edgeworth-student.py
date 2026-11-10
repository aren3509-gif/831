from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
O=Path(__file__).parent
font=FontProperties(fname='C:/Windows/Fonts/msyh.ttc')
plt.rcParams['font.family']=font.get_name()
plt.rcParams['axes.unicode_minus']=False
for answer in [False]:  # 本候选只重出学生空盒，既有正确答案图字节保留
 fig,ax=plt.subplots(figsize=(9,8.8),dpi=160)
 fig.subplots_adjust(left=.14,right=.84,bottom=.15,top=.84)
 ax.set(xlim=(0,4),ylim=(0,4),xticks=np.arange(5),yticks=np.arange(5),aspect='equal')
 ax.grid(alpha=.18)
 if not answer:
  ax.set_title('交换盒作图纸：总资源 (4, 4)\n本轮请按题面标轴、配置、预算线与无差异曲线',pad=20,fontproperties=font)
  ax.set_xlabel('横向刻度',fontproperties=font);ax.set_ylabel('纵向刻度',fontproperties=font)
  fig.text(.14,.045,'学生用图；不含禀赋点、均衡点或核答曲线。',fontproperties=font,fontsize=11)
 else:
  ax.set_title('交换盒核答：双方效用 √(xy)，价格 (1, 1)',pad=57,fontproperties=font)
  ax.set_xlabel('A 的 x（向右增加）',fontproperties=font,labelpad=12)
  ax.set_ylabel('A 的 y（向上增加）',fontproperties=font,labelpad=12)
  top=ax.secondary_xaxis('top',functions=(lambda x:4-x,lambda x:4-x))
  right=ax.secondary_yaxis('right',functions=(lambda y:4-y,lambda y:4-y))
  top.set_xticks(np.arange(5));right.set_yticks(np.arange(5))
  top.set_xlabel('B 的 x（向左增加）',fontproperties=font,labelpad=8)
  right.set_ylabel('B 的 y（向下增加）',fontproperties=font,labelpad=12)
  xx=np.linspace(0,4,401)
  ax.plot(xx,xx,color='#24753b',linewidth=2.2,label='有效族：y_A = x_A')
  ax.plot(xx,4-xx,color='#60646c',linestyle='--',linewidth=1.8,label='预算线：x_A + y_A = 4')
  xa=np.linspace(1,4,400);xb=np.linspace(0,3,400)
  ax.plot(xa,4/xa,color='#1c67bb',linewidth=2,label='A：x_A y_A = 4')
  ax.plot(xb,4-4/(4-xb),color='#cf6b15',linewidth=2,label='B：(4−x_A)(4−y_A) = 4')
  ax.scatter([3,2],[1,2],color=['#90206a','#202125'],s=46,zorder=5)
  ax.annotate('E：A(3,1)，B(1,3)',(3,1),xytext=(1.93,.48),fontsize=10.5,fontproperties=font,arrowprops={'arrowstyle':'-','color':'#90206a'})
  ax.annotate('C：双方(2,2)\n两曲线斜率均 −1',(2,2),xytext=(.15,2.15),fontsize=10.5,fontproperties=font,arrowprops={'arrowstyle':'-','color':'#202125'})
  ax.annotate('A 原点',(0,0),xytext=(.12,.12),fontsize=10,fontproperties=font)
  ax.annotate('B 原点',(4,4),xytext=(3.25,3.74),fontsize=10,fontproperties=font)
  ax.legend(loc='upper left',bbox_to_anchor=(-.02,-.16),ncol=2,fontsize=9,frameon=False,prop=font)
 fig.savefig(O/('edgeworth-answer.png' if answer else 'edgeworth-student.png'),facecolor='white',bbox_inches='tight',pad_inches=.25)
 fig.savefig(O/'edgeworth-student.svg',facecolor='white',bbox_inches='tight',pad_inches=.25)
 plt.close(fig)
print('saved student PNG and SVG; answer figure untouched')
