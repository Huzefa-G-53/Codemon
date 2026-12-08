import shutil

import pytest

from app.services.domain_types import TestCaseSpec
from app.services.error_classifier import classify_error, detect_sanitizer_fault
from app.services.sandbox_runner import (
    _build_docker_run_cmd,
    _effective_memory_mb,
    _execute_local_async,
    _normalize_java_source,
)
from app.services.solution_guard import (
    compute_structural_similarity,
    inspect_coach_response,
)


def test_docker_args_jvm_memory_floor_and_cpp_asan() -> None:
    """Java enforces 384m memory floor + 64m /tmp tmpfs; sanitized C++ gets 256m + ASAN_OPTIONS."""
    assert _effective_memory_mb(128, sanitize=False, language="java") == 384
    assert _effective_memory_mb(128, sanitize=True, language="cpp") == 256
    assert _effective_memory_mb(128, sanitize=False, language="python") == 128

    java_cmd = _build_docker_run_cmd(
        container_name="sbx_java_test",
        host_workspace_dir="/tmp/ws",
        memory_limit_mb=128,
        sanitize=True,
        language="java",
        entrypoint_cmd=["/bin/sh", "-c", "true"],
    )
    assert "--memory=384m" in java_cmd
    assert "--memory-swap=384m" in java_cmd
    assert "/tmp:rw,exec,nosuid,size=64m" in java_cmd

    cpp_cmd = _build_docker_run_cmd(
        container_name="sbx_cpp_test",
        host_workspace_dir="/tmp/ws",
        memory_limit_mb=128,
        sanitize=True,
        language="cpp",
        entrypoint_cmd=["/bin/sh", "-c", "true"],
    )
    assert "--memory=256m" in cpp_cmd
    assert any(arg.startswith("ASAN_OPTIONS=") for arg in cpp_cmd)


def test_java_and_cpp_error_classification() -> None:
    """Java exceptions and C++ compiler/ASan signatures map to canonical ErrorTags."""
    assert (
        classify_error(
            "java",
            "run",
            1,
            'Exception in thread "main" java.lang.NullPointerException: Cannot invoke "String.length()"',
            passed=False,
        )
        == "null_deref"
    )
    assert (
        classify_error(
            "java",
            "run",
            1,
            'Exception in thread "main" java.lang.ArrayIndexOutOfBoundsException: Index 4 out of bounds',
            passed=False,
        )
        == "out_of_bounds"
    )
    assert (
        classify_error(
            "java",
            "run",
            1,
            'Exception in thread "main" java.lang.StackOverflowError\n\tat Main.f(Main.java:4)',
            passed=False,
        )
        == "infinite_loop"
    )
    assert (
        classify_error(
            "java",
            "run",
            1,
            'Exception in thread "main" java.lang.ArithmeticException: / by zero',
            passed=False,
        )
        == "zero_division"
    )
    assert (
        classify_error(
            "java",
            "run",
            1,
            'Exception in thread "main" java.lang.OutOfMemoryError: Java heap space',
            passed=False,
        )
        == "memory_corruption"
    )
    assert (
        classify_error(
            "java",
            "compile",
            1,
            "Main.java:5: error: ';' expected",
            passed=False,
        )
        == "syntax_error"
    )

    # C++20 compiler & ASan faults
    assert (
        classify_error(
            "cpp",
            "compile",
            1,
            "main.cpp:4:12: error: expected ';' before 'return'",
            passed=False,
        )
        == "syntax_error"
    )
    uaf_tag, _ = detect_sanitizer_fault(
        "==12==ERROR: AddressSanitizer: heap-use-after-free on address 0x602000000010"
    )
    assert uaf_tag == "memory_corruption"
    mismatch_tag, _ = detect_sanitizer_fault(
        "==12==ERROR: AddressSanitizer: new-delete-type-mismatch on address 0x602000000010"
    )
    assert mismatch_tag == "memory_corruption"
    oob_tag, _ = detect_sanitizer_fault(
        "==12==ERROR: AddressSanitizer: stack-buffer-overflow on address 0x7ffc1234"
    )
    assert oob_tag == "out_of_bounds"


def test_solution_guard_structural_similarity_cpp_and_java() -> None:
    """tree-sitter-cpp and tree-sitter-java catch renamed solution leaks in Coach mode."""
    cpp_ref = """
#include <iostream>
#include <vector>
int main() {
    int n;
    std::cin >> n;
    int sum = 0;
    for (int i = 0; i < n; ++i) {
        int val;
        std::cin >> val;
        if (val > 0) sum += val;
    }
    std::cout << sum << "\\n";
    return 0;
}
"""
    cpp_renamed = """
#include <iostream>
#include <vector>
int main() {
    int count;
    std::cin >> count;
    int total = 0;
    for (int idx = 0; idx < count; ++idx) {
        int num;
        std::cin >> num;
        if (num > 0) total += num;
    }
    std::cout << total << "\\n";
    return 0;
}
"""
    assert compute_structural_similarity(cpp_renamed, cpp_ref, "cpp") >= 0.85
    verdict_cpp = inspect_coach_response(
        f"Here is the answer:\n```cpp\n{cpp_renamed}\n```",
        cpp_ref,
        "cpp",
        error_tag="logic_mismatch",
    )
    assert verdict_cpp.leaked is True

    java_ref = """
import java.util.*;
public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        int n = sc.nextInt();
        int sum = 0;
        for (int i = 0; i < n; i++) {
            int x = sc.nextInt();
            if (x % 2 == 0) sum += x;
        }
        System.out.println(sum);
    }
}
"""
    java_renamed = """
import java.util.*;
public class Solution {
    public static void main(String[] argv) {
        Scanner in = new Scanner(System.in);
        int len = in.nextInt();
        int acc = 0;
        for (int k = 0; k < len; k++) {
            int item = in.nextInt();
            if (item % 2 == 0) acc += item;
        }
        System.out.println(acc);
    }
}
"""
    assert compute_structural_similarity(java_renamed, java_ref, "java") >= 0.85
    verdict_java = inspect_coach_response(
        f"Try this:\n```java\n{java_renamed}\n```",
        java_ref,
        "java",
        error_tag="logic_mismatch",
    )
    assert verdict_java.leaked is True


@pytest.mark.asyncio
async def test_cpp20_local_compilation_and_stdin_execution() -> None:
    if shutil.which("g++") is None:
        pytest.skip("g++ not available on local host")

    cpp_code = """
#include <iostream>
int main() {
    int a = 0, b = 0;
    if (std::cin >> a >> b) {
        std::cout << (a + b) << "\\n";
    }
    return 0;
}
"""
    res = await _execute_local_async(
        language="cpp",
        source_code=cpp_code,
        test_cases=[
            TestCaseSpec(stdin="7 15\n", expected_stdout="22\n", is_hidden=False),
            TestCaseSpec(stdin="-3 10\n", expected_stdout="7\n", is_hidden=True),
        ],
        time_limit_ms=2000,
        sanitize=True,
    )
    assert res.passed is True
    assert res.exit_code == 0


@pytest.mark.asyncio
async def test_java_normalization_and_local_execution() -> None:
    src = """
import java.util.Scanner;
public class CustomSolver {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        int a = sc.nextInt();
        int b = sc.nextInt();
        System.out.println(a * b);
    }
}
"""
    assert "public class Main" in _normalize_java_source(src)

    if shutil.which("javac") is None or shutil.which("java") is None:
        pytest.skip("javac/java not available on local host")

    res = await _execute_local_async(
        language="java",
        source_code=src,
        test_cases=[
            TestCaseSpec(stdin="6 7\n", expected_stdout="42\n", is_hidden=False),
            TestCaseSpec(stdin="0 99\n", expected_stdout="0\n", is_hidden=True),
        ],
        time_limit_ms=3000,
        sanitize=True,
    )
    assert res.passed is True
    assert res.exit_code == 0
