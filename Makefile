LATEXMK ?= latexmk
LATEXMK_FLAGS := -xelatex -synctex=1 -interaction=nonstopmode -halt-on-error \
	-e '$$xelatex = "xelatex -cnf-line=extra_mem_bot=10000000 %O %S"'

IMAGE_LAYOUT_OUTPUT := tools/typeset/generated_image_layout.tex
EXPORT_SCRIPT := tools/export/export_year.py
.PHONY: all pdf pdf-main pdf-answer image-layout export-year export-all clean

# make export-year 2026 answers 这类目标后裸参数：从 MAKECMDGOALS 里剔除真实目标
KNOWN_GOALS := all pdf pdf-main pdf-answer image-layout export-year export-all clean
export-extra := $(filter-out $(KNOWN_GOALS),$(MAKECMDGOALS))
# 剩下的词不是真目标，给它们空规则，避免 make 报 “没有规则可制作目标”
ifneq ($(strip $(export-extra)),)
$(export-extra):
	@:
endif

all: pdf

pdf: image-layout
	+$(MAKE) --no-print-directory -j2 pdf-main pdf-answer

pdf-main: image-layout
	$(LATEXMK) $(LATEXMK_FLAGS) Compilation.tex

pdf-answer: image-layout
	$(LATEXMK) $(LATEXMK_FLAGS) Compilation-answer.tex

image-layout: $(IMAGE_LAYOUT_OUTPUT)

# 按年导出单文件试卷到 output/<年份>/（导出前先整体清理该目录再重建）：
# 先生成可独立编译的 tex，再渲染同名 PDF
# 用法（位置参数与变量可混用）：
#   make export-year 2026                 # 只出试卷版（不含答案）
#   make export-year 2026 answers         # 只出解析版 解析版-卷名.pdf（含答案与解析）
#   make export-year 2021-2026 answers    # 年份闭区间，可跨多年
#   make export-year 2001 force no-pdf    # 强制重编 / 只生成 tex
#   make export-year YEAR=2001 ANSWERS=1  # 旧变量写法仍然支持
export-year:
	@year="$(YEAR)"; flags=""; \
	for a in $(export-extra); do \
		case "$$a" in \
			[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]) year="$$a" ;; \
			[0-9][0-9][0-9][0-9]) year="$$a" ;; \
			answers|answer) flags="$$flags --answers" ;; \
			force) flags="$$flags --force" ;; \
			no-pdf) flags="$$flags --no-pdf" ;; \
			*) echo "忽略未知参数: $$a" ;; \
		esac; \
	done; \
	test -n "$$year" || { echo "用法: make export-year <年份或区间> [answers] [force] [no-pdf]  或  make export-year YEAR=<年份> ANSWERS=1"; exit 2; }; \
	python3 $(EXPORT_SCRIPT) "$$year" $$flags $(EXPORT_FLAGS) $(if $(ANSWERS),--answers)

# 导出 content/ 下全部年份（tex + pdf；可加 answers 或 ANSWERS=1 一并出解析版）
export-all:
	@if echo " $(export-extra) " | grep -qE ' (answers|answer) '; then \
		python3 $(EXPORT_SCRIPT) --all $(EXPORT_FLAGS) --answers; \
	else \
		python3 $(EXPORT_SCRIPT) --all $(EXPORT_FLAGS) $(if $(ANSWERS),--answers); \
	fi

clean:
	$(LATEXMK) -C Compilation.tex
	$(LATEXMK) -C Compilation-answer.tex
