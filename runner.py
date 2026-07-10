import sys
import llvmlite.binding as llvm
import codegen
import runtime
import ctypes


def create_execution_engine():
    target = llvm.Target.from_default_triple()
    target_machine = target.create_target_machine()
    backing_module = llvm.parse_assembly("")
    engine = llvm.create_mcjit_compiler(backing_module, target_machine)
    return target_machine, engine


def main():
    llvm.initialize()
    llvm.initialize_native_target()
    llvm.initialize_native_asmprinter()

    runtime.inject()

    filename = sys.argv[1]
    assert filename.endswith('.epp')

    src_module = codegen.codegen(sys.argv[1])
    with open(filename[:-4] + '.ll', 'w') as f:
        f.write(str(src_module) + '\n')

    target_machine, engine = create_execution_engine()
    with engine:
        module = llvm.parse_assembly(str(src_module))
        module.verify()

        with open(filename[:-4] + '.bc', 'wb') as f:
            f.write(module.as_bitcode())

        pass_manager = llvm.PassManagerBuilder()
        pass_manager.opt_level = 3
        pass_manager.loop_vectorize = True
        module_pass = llvm.ModulePassManager()
        target_machine.add_analysis_passes(module_pass)
        pass_manager.populate(module_pass)
        module_pass.run(module)

        with open(filename[:-4] + '.opt.bc', 'wb') as f:
            f.write(module.as_bitcode())

        engine.add_module(module)
        engine.finalize_object()
        engine.run_static_constructors()

        main_ptr = engine.get_function_address('main')
        ret = ctypes.CFUNCTYPE(ctypes.c_int64)(main_ptr)()
        sys.exit(ret)


if __name__ == '__main__':
    main()
