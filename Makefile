LATEXMK ?= latexmk
LATEXMK_FLAGS := -xelatex -synctex=1 -interaction=nonstopmode -halt-on-error \
	-e '$$xelatex = "xelatex -cnf-line=extra_mem_bot=10000000 %O %S"'

IMAGE_LAYOUT_OUTPUT := tools/typeset/generated_image_layout.tex
EXPORT_SCRIPT := tools/export/export_year.py
.PHONY: all pdf pdf-main pdf-answer image-layout export-year export-all clean

all: pdf

pdf: image-layout
	+$(MAKE) --no-print-directory -j2 pdf-main pdf-answer

pdf-main: image-layout
	$(LATEXMK) $(LATEXMK_FLAGS) Compilation.tex

pdf-answer: image-layout
	$(LATEXMK) $(LATEXMK_FLAGS) Compilation-answer.tex

image-layout: $(IMAGE_LAYOUT_OUTPUT)

# 按年导出单文件试卷到 output/<年份>/：先生成可独立编译的 tex，再渲染同名 PDF
# 用法：make export-year YEAR=2001              （可选 EXPORT_FLAGS="--force --jobs 4"）
#       make export-year YEAR=2001 ANSWERS=1     （额外输出解析版 解析版-卷名.pdf）
export-year:
	@test -n "$(YEAR)" || { echo "用法: make export-year YEAR=<四位年份>，如 make export-year YEAR=2001"; exit 2; }
	python3 $(EXPORT_SCRIPT) $(YEAR) $(EXPORT_FLAGS) $(if $(ANSWERS),--answers)

# 导出 content/ 下全部年份（tex + pdf；可加 ANSWERS=1 一并出解析版）
export-all:
	python3 $(EXPORT_SCRIPT) --all $(EXPORT_FLAGS) $(if $(ANSWERS),--answers)

clean:
	$(LATEXMK) -C Compilation.tex
	$(LATEXMK) -C Compilation-answer.tex
