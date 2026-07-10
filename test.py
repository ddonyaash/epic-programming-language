#!/usr/bin/env python3
import subprocess
import os
import sys
import shutil
import glob


class TestsNotPassed(Exception):
    pass


subtasks = []
if len(sys.argv) == 1:
    subtasks = [1, 2, 3, 4, 5, 6, 7, 8, 9]  # all of them
elif len(sys.argv) == 2:
    subtasks = [int(sys.argv[1])]  # only one subtask
else:
    assert False, 'bad number of arguments'

tmp_dir = '__epic_pp_tmp'

if os.path.exists(tmp_dir):
    shutil.rmtree(tmp_dir)
os.makedirs(tmp_dir, exist_ok=True)
try:
    for subtask in subtasks:
        print(f'Testing subtask {subtask}')
        pref = f'tests/{subtask}'
        tests = [os.path.basename(s).removesuffix('.epp') for s in glob.glob(f'{pref}/*.epp')]
        tests.sort()
        for test in tests:
            src = f'{pref}/{test}.epp'
            prog = f'{tmp_dir}/prog{subtask}_{test}.epp'
            shutil.copy(src, prog)
            exp_ans = open(f'{pref}/{test}.out').read()
            passed = False
            try:
                got_ans = subprocess.check_output(['python3', 'runner.py', prog], universal_newlines=True)
                if got_ans == exp_ans:
                    passed = True
                else:
                    print(f'Program {src} returned different output.')
                    print('Expected:')
                    print('-------')
                    print(exp_ans)
                    print('-------')
                    print('Got:')
                    print('-------')
                    print(got_ans)
                    print('-------')
            except subprocess.SubprocessError as e:
                print(f'Program {src} crashed: {e}')
                passed = False
            if not passed:
                raise TestsNotPassed()
    print('Tests passed ;)')
except TestsNotPassed:
    print('Tests not passed ;(')
    sys.exit(1)
finally:
    shutil.rmtree(tmp_dir, ignore_errors=True)
