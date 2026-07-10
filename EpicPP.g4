grammar EpicPP;

// Lexer rules
DECIMAL: ('0' | [1-9][0-9]*);
HEXADECIMAL: '0x' [0-9A-Fa-f]+;
FLOAT: ('.' [0-9]+ | [0-9]+ '.' [0-9]*) ([eE] ('+' | '-')? [0-9]+)? | [0-9]+ [eE] ('+' | '-')? [0-9]+;
CHAR: '\'' (~[\\'] | '\\x'([0-9A-Fa-f][0-9A-Fa-f]) | '\\'[nt'"\\] ) '\'';
STRING: '"' (~[\\"] | '\\x'([0-9A-Fa-f][0-9A-Fa-f]) | '\\'[nt'"\\] )* '"';
BOOL: 'true' | 'false';
NULL: 'null';
NONE: 'none';
IDENT: [a-zA-Z_] [a-zA-Z0-9_]*;
SPACE: [ \t\n] -> skip;
COMMENT: '//' (~[\n])* '\n' -> skip;

// Parser rules
program: decl* EOF;

decl: func | struct;

func: 'func' name=IDENT '(' (typedVar (',' typedVar)*)? ')' ':' type '{' stmt* '}';
struct: 'struct' name=IDENT '{' (typedVar ';')* '}';

typedVar: name=IDENT ':' type;

stmt: simple ';' # SimpleStmt
    | '{' stmt* '}' # BlockStmt
    | 'for' var=IDENT 'in' start=expr '..' end=expr 'do' stmt # ForStmt
    | 'while' expr 'do' stmt # WhileStmt
    | 'if' expr 'then' if_true=stmt ( 'else' if_false=stmt )? # IfStmt
    ;

simple: # EmptyStmt
      | expr # ExprStmt
      | 'var' var=IDENT ':' type ('=' init=expr)? # DeclStmt
      | lhs=expr '=' rhs=expr # AssignStmt
      | 'break' # BreakStmt
      | 'continue' # ContinueStmt
      | 'return' expr? # ReturnStmt
      | 'delete' expr # DeleteStmt
      ;

expr: base=expr '[' idx=expr ']' # IndexExpr
    | expr op=('.' | '->') field=IDENT # DotExpr
    | expr '@' ty=('i32'|'i64'|'f32'|'f64'|'char') # ConvExpr
    | op=('+' | '-' | '!' | '*' | '&') expr # UnaryExpr
    | lhs=expr op=('*' | '/' | '%') rhs=expr # BinExpr
    | lhs=expr op=('+' | '-') rhs=expr # BinExpr
    | lhs=expr op=('<' | '<=' | '>' | '>=' | '==' | '!=') rhs=expr # BinExpr
    | lhs=expr op=('&' | '|') rhs=expr # BinExpr
    | '(' expr ')' # ParenExpr
    | literal # LiteralExpr
    | var=IDENT # VarExpr
    | base=IDENT '(' (expr (',' expr)*)? ')' # CallExpr
    | 'new' type # NewExpr
    | 'new' '[' expr ']' type # NewArrayExpr
    ;

literal: DECIMAL # Dec
       | HEXADECIMAL # Hex
       | FLOAT # Float
       | CHAR # Char
       | STRING # String
       | BOOL # Bool
       | NULL # Null
       | NONE # None
       ;

type: ('i32' | 'i64' | 'f32' | 'f64' | 'bool' | 'char' | 'none') # BuiltinType
    | ty=IDENT # UserType
    | '*' type # PtrType
    ;
