import sys

from antlr4 import CommonTokenStream, FileStream
from antlr4.error.ErrorListener import ConsoleErrorListener, ErrorListener
from llvmlite import ir

from EpicPPLexer import EpicPPLexer
from EpicPPParser import EpicPPParser
from EpicPPVisitor import EpicPPVisitor


class ErrorHandler(ErrorListener):
    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
        _ = recognizer
        _ = offendingSymbol
        _ = e
        print(f"syntax error: {line}:{column}: {msg}")
        sys.exit(1)


class IRBuilder(EpicPPVisitor):
    def __inject_system_funcs(self):
        """inject pre-defined system functions that you will need for your implementation"""

        self.__calloc_func = ir.Function(
            self.module,
            ir.FunctionType(
                args=[ir.IntType(64), ir.IntType(64)],
                return_type=ir.PointerType(ir.IntType(8)),
            ),
            name="$sys_calloc",
        )

        self.__free_func = ir.Function(
            self.module,
            ir.FunctionType(
                args=[ir.PointerType(ir.IntType(8))],
                return_type=ir.VoidType(),
            ),
            name="$sys_free",
        )

        self.__write_i64_func = ir.Function(
            self.module,
            ir.FunctionType(
                args=[ir.IntType(64)],
                return_type=ir.VoidType(),
            ),
            name="$sys_write_i64",
        )

        self.__write_f64_func = ir.Function(
            self.module,
            ir.FunctionType(
                args=[ir.DoubleType()],
                return_type=ir.VoidType(),
            ),
            name="$sys_write_f64",
        )

        self.__write_bool_func = ir.Function(
            self.module,
            ir.FunctionType(
                args=[ir.IntType(1)],
                return_type=ir.VoidType(),
            ),
            name="$sys_write_bool",
        )

        self.__write_char_func = ir.Function(
            self.module,
            ir.FunctionType(
                args=[ir.IntType(8)],
                return_type=ir.VoidType(),
            ),
            name="$sys_write_char",
        )

        self.__write_str_func = ir.Function(
            self.module,
            ir.FunctionType(
                args=[ir.PointerType(ir.IntType(8))],
                return_type=ir.VoidType(),
            ),
            name="$sys_write_str",
        )

    class LValue:
        """Represents a location that can be assigned to"""
        def __init__(self, ptr, type_):
            self.ptr = ptr  # LLVM pointer to the location
            self.type = type_  # Type of the value stored at this location
    
    def __load_if_needed(self, value):
        """Convert an LValue to an rvalue if needed by loading from memory"""
        if isinstance(value, self.LValue):
            return self.builder.load(value.ptr)
        return value

    def __sizeof(self, ll):
        return self.builder.ptrtoint(
            self.builder.gep(ir.Constant(ir.PointerType(ll), None), [ir.Constant(ir.IntType(64), 1)]), ir.IntType(64))
    
    def __create_string_literal(self, value):
        """Create a global constant for a string literal."""
        value_bytes = (value + "\x00").encode("utf-8")  # Add NUL terminator
        str_type = ir.ArrayType(ir.IntType(8), len(value_bytes))

        # Generate a unique name for the string
        var_name = self.__generate_unique_name("str")
        var = ir.GlobalVariable(self.module, str_type, var_name)
        var.global_constant = True
        var.linkage = "internal"
        var.initializer = ir.Constant(str_type, [ir.Constant(ir.IntType(8), b) for b in value_bytes])

        return self.builder.bitcast(var, ir.PointerType(ir.IntType(8)))


    def __init__(self):
        self.module = ir.Module(name="main")
        self.builder = None
        self.scopes = []  # Stack to manage variable scopes
        self.functions = {}  # Map function names to LLVM function objects
        self.name_counters = {}  # Counter for unique variable names
        self.struct_types = {}  # Map struct names to their LLVM types
        self.struct_fields = {}  
        self.__inject_system_funcs()

    def __enter_scope(self):
        """Enter a new scope."""
        self.scopes.append({})

    def __exit_scope(self):
        """Exit the current scope."""
        self.scopes.pop()

    def __generate_unique_name(self, base_name):
        """Generate a unique name for the variable."""
        if base_name not in self.name_counters:
            self.name_counters[base_name] = 0
        self.name_counters[base_name] += 1
        return f"{base_name}.{self.name_counters[base_name]}"

    def __find_variable(self, name):
        """Find a variable in the current or outer scopes."""
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        raise ValueError(f"Variable '{name}' not declared")

    def __get_llvm_type(self, var_type):
        """Map EPIC++ types to LLVM types."""
        if var_type.startswith("*"):
            return ir.PointerType(self.__get_llvm_type(var_type[1:]))
        elif var_type == "i64":
            return ir.IntType(64)
        elif var_type == "i32":
            return ir.IntType(32)
        elif var_type == "char":
            return ir.IntType(8)
        elif var_type == "bool":
            return ir.IntType(1)
        elif var_type == "f32":
            return ir.FloatType()
        elif var_type == "f64":
            return ir.DoubleType()
        elif var_type == "none":
            return ir.VoidType()
        elif var_type in self.struct_types:
            return self.struct_types[var_type]
        else:
            raise ValueError(f"Unsupported type: {var_type}")
    

    def __declare_struct(self, ctx):
        """First pass: declare struct type."""
        struct_name = ctx.name.text
        struct_type = self.module.context.get_identified_type(struct_name)
        self.struct_types[struct_name] = struct_type
        self.struct_fields[struct_name] = {}

    def __declare_function(self, ctx):
        """Declare a function."""
        func_name = ctx.name.text
        ret_type = self.__get_llvm_type(ctx.type_().getText())
        param_types = [
            self.__get_llvm_type(typedVar.type_().getText()) for typedVar in ctx.typedVar()
        ]
        func_type = ir.FunctionType(ret_type, param_types)

        # Declare the function in the module
        function = ir.Function(self.module, func_type, name=func_name)
        self.functions[func_name] = function

        # Name the parameters
        for i, typedVar in enumerate(ctx.typedVar()):
            function.args[i].name = typedVar.name.text
    
    def __is_null_expr(self, expr_ctx):
        """Check if an expression is a NULL literal."""
        if hasattr(expr_ctx, "literal") and hasattr(expr_ctx.literal(), "NULL"):
            return True
        return False

    def visitProgram(self, ctx):
        """Process all structs and functions in two passes."""
        # First pass: declare all structs and functions
        for decl in ctx.decl():
            if decl.struct():
                self.__declare_struct(decl.struct())

        for decl in ctx.decl():
            if decl.func():
                self.__declare_function(decl.func())
        
        # Second pass: define struct fields and function bodies
        for decl in ctx.decl():
            if decl.struct():
                self.visit(decl.struct())

        for decl in ctx.decl():
            if decl.func():
                self.visit(decl.func())

    def visitStruct(self, ctx):
        struct_name = ctx.name.text
        struct_type = self.struct_types[struct_name]
        
        # Get field types and create field map
        field_types = []
        for i, field in enumerate(ctx.typedVar()):
            field_name = field.name.text
            field_type = self.__get_llvm_type(field.type_().getText())
            field_types.append(field_type)
            self.struct_fields[struct_name][field_name] = i

        # Set the struct body
        struct_type.set_body(*field_types)

    def visitFunc(self, ctx):
        """Define a function body."""
        func_name = ctx.name.text
        function = self.functions[func_name]
        block = function.append_basic_block(name="entry")
        self.builder = ir.IRBuilder(block)

        self.__enter_scope()  # Start a new scope for the function

        # Allocate space for parameters and copy their values
        for arg in function.args:
            param_alloca = self.builder.alloca(arg.type, name=arg.name)
            self.builder.store(arg, param_alloca)
            self.scopes[-1][arg.name] = param_alloca

        # Create a final return block
        self.return_block = function.append_basic_block(name="return")
        self.return_value = None
        self.return_type = function.function_type.return_type
        if function.function_type.return_type != ir.VoidType():
            self.return_value = self.builder.alloca(function.function_type.return_type, name="return_value")

        # Process the function body
        for stmt in ctx.stmt():
            self.visit(stmt)
        
        # Ensure all paths flow to the return block
        if not self.builder.block.is_terminated:
            self.builder.branch(self.return_block)

        # Position at the return block and emit the return instruction
        self.builder.position_at_end(self.return_block)
        if self.return_value:
            ret_val = self.builder.load(self.return_value)
            self.builder.ret(ret_val)
        else:
            self.builder.ret_void()

        self.__exit_scope()


    def visitReturnStmt(self, ctx):
        """Handle return statements."""
        if ctx.expr():
            if self.__is_null_expr(ctx.expr()):
                # converting null to self.return_type
                value = ir.Constant(self.return_type, None)
            else:
                value = self.visit(ctx.expr())
                value = self.__load_if_needed(value)

            if self.return_value:
                # Store the return value in the allocated return slot
                self.builder.store(value, self.return_value)
        # Branch to the return block
        self.builder.branch(self.return_block)


    def visitBlockStmt(self, ctx):
        """Handle block statements and manage scopes."""
        self.__enter_scope()
        for stmt in ctx.stmt():
            self.visit(stmt)
        self.__exit_scope()
    
    def visitIfStmt(self, ctx):
        """Handle if statements."""
        cond_value = self.visit(ctx.expr())
        cond_value = self.__load_if_needed(cond_value)

        # Create blocks for then, else, and merge
        then_block = self.builder.append_basic_block("if_then")
        else_block = self.builder.append_basic_block("if_else") if ctx.if_false else None
        merge_block = self.builder.append_basic_block("if_merge")

        # Branch based on the condition
        self.builder.cbranch(cond_value, then_block, else_block or merge_block)

        # Then branch
        self.builder.position_at_end(then_block)
        self.visit(ctx.if_true)
        if not self.builder.block.is_terminated:
            self.builder.branch(merge_block)

        # Else branch
        if else_block:
            self.builder.position_at_end(else_block)
            self.visit(ctx.if_false)
            if not self.builder.block.is_terminated:
                self.builder.branch(merge_block)

        # Merge block
        self.builder.position_at_end(merge_block)
    
    def visitWhileStmt(self, ctx):
        """Handle while loops."""
        cond_block = self.builder.append_basic_block("while_cond")
        body_block = self.builder.append_basic_block("while_body")
        exit_block = self.builder.append_basic_block("while_exit")

        # Branch to the condition block
        self.builder.branch(cond_block)

        # Condition block
        self.builder.position_at_end(cond_block)
        cond_value = self.visit(ctx.expr())
        cond_value = self.__load_if_needed(cond_value)
        # cond_value = self.builder.trunc(cond_value, ir.IntType(1))
        self.builder.cbranch(cond_value, body_block, exit_block)

        # Body block
        self.builder.position_at_end(body_block)
        self.break_block = exit_block  # Set up break handling
        self.continue_block = cond_block  # Set up continue handling
        self.visit(ctx.stmt())
        if not self.builder.block.is_terminated:
            self.builder.branch(cond_block)

        # Exit block
        self.builder.position_at_end(exit_block)
    
    def visitForStmt(self, ctx):
        """Handle for loops."""
        start_value = self.visit(ctx.start)
        start_value = self.__load_if_needed(start_value)
        end_value = self.visit(ctx.end)
        end_value = self.__load_if_needed(end_value)

        # Declare the loop variable
        var_name = ctx.var.text
        var_alloca = self.builder.alloca(start_value.type, name=var_name)
        self.builder.store(start_value, var_alloca)

        # Create blocks for condition, body, increment, and exit
        cond_block = self.builder.append_basic_block("for_cond")
        body_block = self.builder.append_basic_block("for_body")
        inc_block = self.builder.append_basic_block("for_inc")
        exit_block = self.builder.append_basic_block("for_exit")

        # Branch to the condition block
        self.builder.branch(cond_block)

        # Condition block
        self.builder.position_at_end(cond_block)
        loop_var = self.builder.load(var_alloca)
        cond_value = self.builder.icmp_signed("<", loop_var, end_value)
        self.builder.cbranch(cond_value, body_block, exit_block)

        # Body block
        self.builder.position_at_end(body_block)
        self.break_block = exit_block  # Set up break handling
        self.continue_block = inc_block  # Set up continue handling
        self.__enter_scope()
        self.scopes[-1][var_name] = var_alloca
        self.visit(ctx.stmt())
        self.__exit_scope()
        if not self.builder.block.is_terminated:
            self.builder.branch(inc_block)

        # Increment block
        self.builder.position_at_end(inc_block)
        next_value = self.builder.add(loop_var, ir.Constant(loop_var.type, 1))
        self.builder.store(next_value, var_alloca)
        self.builder.branch(cond_block)

        # Exit block
        self.builder.position_at_end(exit_block)

    def visitBreakStmt(self, ctx):
        """Handle break statements."""
        if not self.break_block:
            raise ValueError("Break statement outside of a loop")
        self.builder.branch(self.break_block)

    def visitContinueStmt(self, ctx):
        """Handle continue statements."""
        if not self.continue_block:
            raise ValueError("Continue statement outside of a loop")
        self.builder.branch(self.continue_block)


    def visitDeclStmt(self, ctx):
        """Handle variable declarations."""
        var_name = ctx.var.text
        var_type = ctx.type_().getText()
        llvm_type = self.__get_llvm_type(var_type)

        # Generate a unique LLVM name
        unique_name = self.__generate_unique_name(var_name)

        # Allocate space for the variable
        var_alloca = self.builder.alloca(llvm_type, name=unique_name)

        # Initialize if an initializer is provided
        if ctx.expr():
            # Default value
            init_value = self.visit(ctx.expr())
            init_value = self.__load_if_needed(init_value)
            
            if hasattr(ctx.expr(), "literal"):
                if(hasattr(ctx.expr().literal(), "NULL")):
                    init_value = ir.Constant(var_alloca.type.pointee, None)

            self.builder.store(init_value, var_alloca)

        # Add the unique name to the current scope
        self.scopes[-1][var_name] = var_alloca

    def visitAssignStmt(self, ctx):
        """Handle variable assignments."""

        lhs = self.visit(ctx.lhs)
        if not isinstance(lhs, self.LValue):
            raise ValueError("Left side of assignment must be an lvalue")
        
        # Default value
        value = self.visit(ctx.rhs)
        value = self.__load_if_needed(value)

        if hasattr(ctx.rhs, "literal"):
            # print("LOOKINT LITERAL")
            if(hasattr(ctx.rhs.literal(), "NULL")):
                # print("LOOKING HERE")
                value = ir.Constant(lhs.type, None)

        # Store the value in the variable
        self.builder.store(value, lhs.ptr)

    def visitExprStmt(self, ctx):
        """Process an expression statement."""
        result = self.visit(ctx.expr())
        if result is None:
            return  # `none` expressions generate no code
    
    def visitDeleteStmt(self, ctx):
        """Handle delete ptr statements."""
        ptr = self.visit(ctx.expr())
        ptr = self.__load_if_needed(ptr)
        cast_ptr = self.builder.bitcast(ptr, ir.PointerType(ir.IntType(8)))
        self.builder.call(self.__free_func, [cast_ptr])
    
    def visitIndexExpr(self, ctx):
        """Handle array indexing."""
        base = self.visit(ctx.base)  # The base pointer
        base = self.__load_if_needed(base)
        index = self.visit(ctx.idx)  # The index expression
        index = self.__load_if_needed(index)
        index = self.builder.sext(index, ir.IntType(64))  # Ensure index is i64

        
        element_ptr = self.builder.gep(base, [index])
        return self.LValue(element_ptr, base.type.pointee)

    def visitDotExpr(self, ctx):
        """Handle member access with '.' and '->' operators."""
        base = self.visit(ctx.expr())
        field_name = ctx.field.text
        op = ctx.op.text

        if op == '->':
            # For -> operator, base just needs to be a pointer (can be rvalue)
            base_ptr = self.__load_if_needed(base)
            if not isinstance(base_ptr.type, ir.PointerType):
                raise ValueError("Base of -> operator must be a pointer type")
            base_type = base_ptr.type.pointee
        else:  # op == '.'
            # For . operator, base must be an lvalue
            if not isinstance(base, self.LValue):
                raise ValueError("Base of . operator must be an lvalue")
            base_ptr = base.ptr
            base_type = base.type

        # Get the struct type name
        if isinstance(base_type, ir.IdentifiedStructType):
            struct_name = base_type.name
        else:
            raise ValueError(f"Cannot access field of non-struct type: {base_type}")

        # Get the field index
        if field_name not in self.struct_fields[struct_name]:
            raise ValueError(f"Field {field_name} not found in struct {struct_name}")
        field_idx = self.struct_fields[struct_name][field_name]

        # Create a GEP instruction to get the field pointer
        zero = ir.Constant(ir.IntType(32), 0)
        field_idx_const = ir.Constant(ir.IntType(32), field_idx)
        
        field_ptr = self.builder.gep(base_ptr, [zero, field_idx_const], inbounds=True)

        # Return an LValue representing the field
        return self.LValue(field_ptr, field_ptr.type.pointee)


    def visitNewExpr(self, ctx):
        """Handle new T expressions."""
        llvm_type = self.__get_llvm_type(ctx.type_().getText())
        size = self.__sizeof(llvm_type)
        calloc_result = self.builder.call(self.__calloc_func, [
            ir.Constant(ir.IntType(64), 1),  # Allocate 1 element
            size,
        ])
        return self.builder.bitcast(calloc_result, ir.PointerType(llvm_type))

    def visitNewArrayExpr(self, ctx):
        """Handle new[x] T expressions."""
        llvm_type = self.__get_llvm_type(ctx.type_().getText())
        num_elements = self.visit(ctx.expr())
        num_elements = self.__load_if_needed(num_elements)
        num_elements = self.builder.sext(num_elements, ir.IntType(64))

        size = self.__sizeof(llvm_type)
        calloc_result = self.builder.call(self.__calloc_func, [num_elements, size])

        return self.builder.bitcast(calloc_result, ir.PointerType(llvm_type))


    def visitVarExpr(self, ctx):
        """Variables are lvalues - return pointer to their location"""
        var_name = ctx.var.text
        var_ptr = self.__find_variable(var_name)

        # Returning LValue without resolving the symbol
        # Symbol resolution e.g builder.load() will be done in LValue class only when needed
        return self.LValue(var_ptr, var_ptr.type.pointee)

    def visitCallExpr(self, ctx):
        """Process a call to the write() function."""
        func_name = ctx.base.text
        if func_name != "write":
            # Prepare arguments
            func = self.functions[func_name]
            args = [self.visit(arg) for arg in ctx.expr()]
            args = [self.__load_if_needed(arg) for arg in args]

            # Call the function
            return self.builder.call(func, args)
        
        for arg in ctx.expr():
            arg_value = self.visit(arg)
            arg_value = self.__load_if_needed(arg_value)

            if arg_value.type == ir.PointerType(ir.IntType(8)):
                self.builder.call(self.__write_str_func, [arg_value])
            elif arg_value.type == ir.DoubleType():
                self.builder.call(self.__write_f64_func, [arg_value])
            elif arg_value.type == ir.FloatType():
                cast_value = self.builder.fpext(arg_value, ir.DoubleType())
                self.builder.call(self.__write_f64_func, [cast_value])
            elif arg_value.type == ir.IntType(64):
                self.builder.call(self.__write_i64_func, [arg_value])
            elif arg_value.type == ir.IntType(32):
                cast_value = self.builder.sext(arg_value, ir.IntType(64))
                self.builder.call(self.__write_i64_func, [cast_value])
            elif arg_value.type == ir.IntType(8):
                self.builder.call(self.__write_char_func, [arg_value])
            elif arg_value.type == ir.IntType(1):
                self.builder.call(self.__write_bool_func, [arg_value])
            else:
                raise ValueError(f"Unsupported argument type: {arg_value.type}")

    def visitUnaryExpr(self, ctx):
        """Process unary expressions."""
        op = ctx.op.text
        value = self.visit(ctx.expr())

        if op == "&":
            # Address-of operator requires an lvalue
            if not isinstance(value, self.LValue):
                raise ValueError("Cannot take address of an rvalue")
            return value.ptr
        
        elif op == "*":
            # Dereference operator
            # Load if expr is an lvalue to get the pointer value
            ptr = self.__load_if_needed(value)
            if not isinstance(ptr.type, ir.PointerType):
                raise ValueError("Cannot dereference non-pointer type")
            # Return an LValue representing the dereferenced location
            return self.LValue(ptr, ptr.type.pointee)
        
        value = self.__load_if_needed(value)
        
        # Returning rvalue
        if op == "-":
            if value.type == ir.FloatType() or value.type == ir.DoubleType():
                return self.builder.fneg(value)
            elif value.type in [ir.IntType(32), ir.IntType(64), ir.IntType(8)]:
                return self.builder.neg(value)
            else:
                raise ValueError(f"Unsupported type for negation: {value.type}")
        elif op == "+":
            return value
        elif op == "!":
            if(value.type != ir.IntType(1)):
                raise ValueError(f"Unsupported type for logical NOT: {value.type}")
            return self.builder.not_(value)  # Boolean NOT


    def visitBinExpr(self, ctx):
        """Process binary expressions."""
        left = self.__load_if_needed(self.visit(ctx.lhs))
        right = self.__load_if_needed(self.visit(ctx.rhs))
        op = ctx.op.text

        if isinstance(left.type, ir.PointerType) or isinstance(right.type, ir.PointerType):
            if op in ["==", "!="]:
                if self.__is_null_expr(ctx.rhs):
                    null_ptr = ir.Constant(left.type, None)
                    return self.builder.icmp_unsigned(op, left, null_ptr)
                elif self.__is_null_expr(ctx.lhs):
                    null_ptr = ir.Constant(right.type, None)
                    return self.builder.icmp_unsigned(op, null_ptr, right)
                return self.builder.icmp_unsigned(op, left, right)
            else:
                raise ValueError(f"Unsupported operation for pointers: {op}")
        if (left.type == ir.FloatType() and right.type == ir.FloatType()) or (left.type == ir.DoubleType() and right.type == ir.DoubleType()):
            if op == "+":
                return self.builder.fadd(left, right)
            elif op == "-":
                return self.builder.fsub(left, right)
            elif op == "*":
                return self.builder.fmul(left, right)
            elif op == "/":
                return self.builder.fdiv(left, right)
            elif op in ("<", "<=", ">", ">=", "==", "!="):
                return self.builder.fcmp_ordered(op, left, right)
        else:
            if op == "+":
                return self.builder.add(left, right)
            elif op == "-":
                return self.builder.sub(left, right)
            elif op == "*":
                return self.builder.mul(left, right)
            elif op == "/":
                return self.builder.sdiv(left, right)
            elif op == "%":
                return self.builder.srem(left, right)
            elif op == "&":
                return self.builder.and_(left, right)  # Boolean AND
            elif op == "|":
                return self.builder.or_(left, right)  # Boolean OR
            elif op in ("<", "<=", ">", ">=", "==", "!="):
                return self.builder.icmp_signed(op, left, right)


    def visitParenExpr(self, ctx):
        """Process parenthesized expressions."""
        return self.visit(ctx.expr())

    # Returns rvalue
    def visitConvExpr(self, ctx):
        """Process type conversion expressions."""
        value = self.visit(ctx.expr())
        value = self.__load_if_needed(value)
        target_type = ctx.ty.text

        if target_type == "f32":
            if value.type == ir.DoubleType():
                return self.builder.fptrunc(value, ir.FloatType())  # Narrowing conversion
            elif value.type == ir.FloatType():
                return value
            elif value.type in [ir.IntType(32), ir.IntType(64), ir.IntType(8)]:
                return self.builder.sitofp(value, ir.FloatType())  # Integer to float
        elif target_type == "f64":
            if value.type == ir.FloatType():
                return self.builder.fpext(value, ir.DoubleType())  # Widening conversion
            elif value.type == ir.DoubleType():
                return value
            elif value.type in [ir.IntType(32), ir.IntType(64), ir.IntType(8)]:
                return self.builder.sitofp(value, ir.DoubleType())  # Integer to float
        elif target_type in ["i32", "i64", "i8", "char", "bool", "i1"]:
            if value.type in [ir.FloatType(), ir.DoubleType()]:
                return self.builder.fptosi(value, self.__get_llvm_type(target_type))  # Float to integer
            
        if target_type == "i32":
            if value.type == ir.IntType(8):
                return self.builder.sext(value, ir.IntType(32))  # Extend from i8 to i32
            elif value.type == ir.IntType(64):
                return self.builder.trunc(
                    value, ir.IntType(32)
                )  # Truncate from i64 to i32
            elif value.type == ir.IntType(32):
                return value  # Cast from i32 to i32
        elif target_type == "i64":
            if value.type == ir.IntType(8):
                return self.builder.sext(value, ir.IntType(64))  # Extend from i8 to i64
            elif value.type == ir.IntType(32):
                return self.builder.sext(
                    value, ir.IntType(64)
                )  # Extend from i32 to i64
            elif value.type == ir.IntType(64):
                return value  # Cast from i64 to i64
        elif target_type == "char":
            if value.type == ir.IntType(32) or value.type == ir.IntType(64):
                return self.builder.trunc(value, ir.IntType(8))  # Truncate to i8
            elif value.type == ir.IntType(8):
                return value  # Cast from i8 to i8

        raise ValueError(f"Unsupported conversion from {value.type} to {target_type}")

    def visitLiteralExpr(self, ctx):
        """Process literal expressions."""
        return self.visit(ctx.literal())
    
    def visitUserType(self, ctx):
        """Handle user-defined types (structs)."""
        type_name = ctx.ty.text
        if type_name in self.struct_types:
            return type_name
        raise ValueError(f"Undefined type: {type_name}")
    
    def visitNull(self, ctx):
        return ir.Constant(ir.PointerType(ir.IntType(8)), None)
    
    def visitNone(self, ctx):
        return None
    
    def visitBool(self, ctx):
        ty = ctx.BOOL().getText()
        return ir.Constant(ir.IntType(1), 1 if ty == "true" else 0)
    
    def visitFloat(self, ctx):
        return ir.Constant(ir.DoubleType(), float(ctx.FLOAT().getText()))

    def visitDec(self, ctx: EpicPPParser.DecContext):
        return ir.Constant(ir.IntType(64), int(ctx.DECIMAL().getText()))

    def visitHex(self, ctx: EpicPPParser.HexContext):
        return ir.Constant(ir.IntType(64), int(ctx.HEXADECIMAL().getText(), 16))

    def visitChar(self, ctx):
        """Process character literals, including escape sequences."""
        char_text = ctx.CHAR().getText()
        # Extract the character value between single quotes
        char_literal = char_text[1:-1]

        if len(char_literal) == 1:
            # Single character
            char_value = ord(char_literal)
        elif char_literal.startswith("\\"):
            # Handle escape sequences
            escape_sequences = {
                "n": "\n",
                "t": "\t",
                "r": "\r",
                "0": "\0",
                "\\": "\\",
                "'": "'",
                '"': '"',
                "x": lambda hex_str: chr(int(hex_str, 16)),  # hexadecimal escape
            }

            if char_literal[1] in escape_sequences:
                if char_literal[1] == "x":
                    # Handle hexadecimal escape: '\xNN'
                    char_value = ord(escape_sequences["x"](char_literal[2:]))
                else:
                    # Standard escape sequence
                    char_value = ord(escape_sequences[char_literal[1]])
            else:
                raise ValueError(f"Unsupported escape sequence: {char_literal}")
        else:
            raise ValueError(f"Invalid character literal: {char_text}")

        return ir.Constant(ir.IntType(8), char_value)
    
    def visitString(self, ctx):
        string = ctx.STRING().getText()[1:-1]  # Extract the string value between double quotes
        # replace escape sequences with real characters
        for escape_sequence in ["\\n", "\\t", "\\r", "\\0", "\\\\", "\\'", '\\"']:
            string = string.replace(escape_sequence, eval(f'"{escape_sequence}"'))

        return self.__create_string_literal(string)


def codegen(filename: str) -> ir.Module:
    # create input stream
    in_stream = FileStream(filename)

    # create a lexer
    lexer = EpicPPLexer(in_stream)
    lexer.addErrorListener(ErrorHandler())
    lexer.removeErrorListener(ConsoleErrorListener.INSTANCE)

    # create a parser with the lexer as an input
    stream = CommonTokenStream(lexer)
    parser = EpicPPParser(stream)
    parser.addErrorListener(ErrorHandler())
    parser.removeErrorListener(ConsoleErrorListener.INSTANCE)

    # use the parser to obtain an abstract syntax tree
    tree = parser.program()

    # create a builder
    builder = IRBuilder()

    # traverse the tree and build the IR
    builder.visit(tree)

    return builder.module