"""
代码缺陷自动修复与测试闭环 Agent
功能：扫描 -> 修复 -> 验证 -> 报告
"""
from __future__ import annotations

import ast
import logging
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-5s | %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger(__name__)


@dataclass
class CodeIssue:
    """代码问题数据结构"""
    line: Optional[int]
    issue_type: str
    message: str
    severity: str = "error"


@dataclass
class FixResult:
    """修复结果数据结构"""
    original_code: str
    fixed_code: str
    issues: list[CodeIssue] = field(default_factory=list)
    fixed_count: int = 0
    test_passed: bool = False
    test_output: str = ""
    score: int = 0
    remaining_issues: int = 0


class CodeAnalyzer:
    """基于 AST + 规则的代码分析器"""

    def __init__(self) -> None:
        self.issue_count = 0

    def scan(self, code: str) -> list[CodeIssue]:
        """扫描代码缺陷"""
        issues: list[CodeIssue] = []

        # 1. AST 语法分析
        try:
            ast.parse(code)
        except SyntaxError as e:
            issues.append(CodeIssue(
                line=e.lineno,
                issue_type="syntax_error",
                message=f"语法错误：{e.msg}"
            ))
            # 如果有语法错误，只返回语法错误，不进行静态规则检测
            self.issue_count = len(issues)
            return issues

        # 2. 静态规则检测（仅在 AST 解析成功时执行）
        lines = code.split("\n")
        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            
            # 规则1：print 无括号
            if stripped.startswith("print ") and "(" not in stripped:
                issues.append(CodeIssue(
                    line=idx,
                    issue_type="print_no_paren",
                    message="print 语句缺少括号"
                ))
            
            # 规则2：条件语句缺少冒号
            if stripped.startswith(("if ", "for ", "while ")) and not stripped.endswith(":"):
                issues.append(CodeIssue(
                    line=idx,
                    issue_type="missing_colon",
                    message="if/for/while 语句缺少冒号"
                ))

        self.issue_count = len(issues)
        return issues


class CodeFixer:
    """智能代码修复器"""

    def fix(self, code: str, issues: list[CodeIssue]) -> str:
        """根据问题列表修复代码"""
        lines = code.split("\n")
        fixed_lines = []

        for line in lines:
            stripped = line.strip()
            new_line = line

            # 规则1：修复 print 语句
            if stripped.startswith("print "):
                # 检查是否缺少括号
                content = stripped[5:].strip()  # 去掉 "print " 后的内容
                if not (content.startswith("(") and content.endswith(")")):
                    # 处理 print "xxx" 或 print 'xxx' 或 print xxx
                    new_line = line.replace(stripped, f"print({content})")

            # 规则2：修复缺少的冒号
            if stripped.startswith(("if ", "for ", "while ")) and not stripped.endswith(":"):
                new_line = new_line + ":"

            fixed_lines.append(new_line)

        return "\n".join(fixed_lines)


class CodeTester:
    """安全代码测试运行器"""

    DEFAULT_TIMEOUT: float = 3.0
    MAX_OUTPUT_LEN: int = 500

    def __init__(self, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.timeout = timeout

    def run(self, code: str) -> tuple[bool, str]:
        """安全运行代码并返回结果"""
        # 创建安全的临时目录
        sandbox = Path(tempfile.gettempdir()) / "code_agent"
        sandbox.mkdir(exist_ok=True)

        test_file = sandbox / f"test_{uuid.uuid4().hex[:8]}.py"

        try:
            # 写入文件
            test_file.write_text(code, encoding="utf-8")
            logger.debug(f"运行测试文件：{test_file}")

            # 执行代码
            result = subprocess.run(
                ["python", str(test_file)],
                capture_output=True,
                text=True,
                timeout=self.timeout
            )

            success = result.returncode == 0
            raw_output = result.stdout if success else result.stderr
            output = self._truncate(raw_output)

            return success, output

        except subprocess.TimeoutExpired:
            return False, "[超时] 执行超时"
        except FileNotFoundError:
            return False, "[错误] Python 解释器未找到"
        except Exception as e:
            logger.error(f"测试执行异常：{e}")
            return False, f"[异常] {e}"
        finally:
            # 清理测试文件 + .pyc 缓存
            self._cleanup(test_file)

    @staticmethod
    def _truncate(text: str, max_len: int = MAX_OUTPUT_LEN) -> str:
        """截断过长输出"""
        return text.strip()[:max_len] + ("..." if len(text) > max_len else "")

    @staticmethod
    def _cleanup(test_file: Path) -> None:
        """清理临时文件"""
        try:
            if test_file.exists():
                test_file.unlink()
            # 清理可能的 .pyc 文件
            pyc_file = test_file.with_suffix(".pyc")
            if pyc_file.exists():
                pyc_file.unlink()
        except OSError as e:
            logger.warning(f"清理文件失败：{e}")


class CodeRepairAgent:
    """代码修复闭环 Agent（总控）"""

    def __init__(self, verbose: bool = False) -> None:
        self.analyzer = CodeAnalyzer()
        self.fixer = CodeFixer()
        self.tester = CodeTester()
        if verbose:
            logging.getLogger().setLevel(logging.DEBUG)

    def repair(self, code: str) -> FixResult:
        """执行完整的代码修复闭环流程"""
        result = FixResult(original_code=code, fixed_code=code)

        print("=" * 55)
        print("代码缺陷自动修复与测试闭环 Agent")
        print("=" * 55)

        # 阶段1：扫描
        print("\n[步骤1] 扫描代码缺陷...")
        issues = self.analyzer.scan(code)
        result.issues = issues

        if not issues:
            print("√ 代码无缺陷")
            result.test_passed = True
            result.score = 100
            return result

        print(f"[警告] 发现 {len(issues)} 个问题：")
        for issue in issues:
            line_info = f"行{issue.line}" if issue.line else ""
            print(f"  * {line_info}：{issue.message}")

        # 阶段2：修复
        print("\n[步骤2] 自动修复中...")
        fixed_code = self.fixer.fix(code, issues)
        result.fixed_code = fixed_code
        result.fixed_count = len(issues)

        # 对比展示
        print("\n修复结果：")
        print("-" * 40)
        print(fixed_code)
        print("-" * 40)

        # 阶段3：二次验证
        remaining = self.analyzer.scan(fixed_code)
        result.remaining_issues = len(remaining)
        status = "√ 无残留问题" if not remaining else f"[警告] 剩余 {len(remaining)} 个问题"
        print(f"\n[二次扫描] {status}")

        # 阶段4：运行测试
        print("\n[步骤3] 运行验证...")
        success, output = self.tester.run(fixed_code)
        result.test_passed = success
        result.test_output = output

        if success:
            print("√ 测试通过：代码可正常运行")
            result.score = self._calc_score(len(issues), len(remaining))
        else:
            print(f"[失败] 测试失败：{output[:150]}")
            result.score = 0

        # 阶段5：报告
        self._print_report(result)
        return result

    @staticmethod
    def _calc_score(original: int, remaining: int) -> int:
        """计算代码质量分数（0-100）"""
        if original == 0:
            return 100
        fix_rate = (original - remaining) / original
        return int(fix_rate * 100)

    @staticmethod
    def _print_report(result: FixResult) -> None:
        """打印闭环报告"""
        print("\n" + "=" * 55)
        print("闭环报告")
        print("=" * 55)
        print(f"原始错误数：{len(result.issues)}")
        print(f"修复数量：  {result.fixed_count}")
        print(f"残留问题：  {result.remaining_issues}")
        print(f"运行状态：  {'√ 通过' if result.test_passed else '× 失败'}")
        print(f"代码评分：  {result.score}/100")
        print("闭环流程：扫描 -> 修复 -> 验证 -> 报告 √")
        print("=" * 55)


# ======================
# 主程序入口
# ======================
if __name__ == "__main__":
    # 示例：有缺陷的代码
    bug_code = '''print "Hello World"
x = 10
if x > 5
    print x
'''

    print("=" * 55)
    print("原始代码：")
    print("=" * 55)
    print(bug_code)

    print("\n" + "=" * 55)
    print("开始自动修复...")
    print("=" * 55 + "\n")

    agent = CodeRepairAgent(verbose=True)
    result = agent.repair(bug_code)

    print("\n" + "=" * 55)
    print("修复完成！")
    print("=" * 55)
    print(f"是否通过测试：{result.test_passed}")
    print(f"代码评分：{result.score}/100")
