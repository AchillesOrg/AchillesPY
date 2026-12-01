"""Recursive-descent parser for AchillesPY."""

from __future__ import annotations

from typing import Any

from . import ast_nodes as ast
from .errors import ParseError
from .lexer import Lexer
from .tokens import Token, TokenType


_ASSIGN_OPS = {
    TokenType.EQ: "=",
    TokenType.PLUS_EQ: "+=",
    TokenType.MINUS_EQ: "-=",
    TokenType.STAR_EQ: "*=",
    TokenType.SLASH_EQ: "/=",
    TokenType.PERCENT_EQ: "%=",
}


class Parser:
    """Parses a token stream into an AchillesPY AST."""

    def __init__(self, tokens: list[Token], filename: str = "<stdin>") -> None:
        self.tokens = tokens
        self.filename = filename
        self.pos = 0

    def _peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def _advance(self) -> Token:
        tok = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def _match(self, *types: TokenType) -> Token | None:
        if self._peek().type in types:
            return self._advance()
        return None

    def _expect(self, tok_type: TokenType, msg: str | None = None) -> Token:
        tok = self._peek()
        if tok.type != tok_type:
            expected = msg or tok_type.name
            raise ParseError(
                f"Expected {expected}, got {tok.type.name} ({tok.value!r})",
                line=tok.line,
                col=tok.col,
                filename=self.filename,
            )
        return self._advance()

    def _skip_newlines(self) -> None:
        while self._peek().type == TokenType.NEWLINE:
            self._advance()

    def _expect_newline(self) -> None:
        if self._peek().type in (TokenType.NEWLINE, TokenType.EOF, TokenType.DEDENT):
            if self._peek().type == TokenType.NEWLINE:
                self._advance()
            return
        tok = self._peek()
        raise ParseError(
            f"Expected newline, got {tok.type.name} ({tok.value!r})",
            line=tok.line,
            col=tok.col,
            filename=self.filename,
        )

    # ------------------------------------------------------------------
    # Entry points
    # ------------------------------------------------------------------

    def parse(self) -> ast.Program:
        stmts: list[ast.Stmt] = []
        self._skip_newlines()
        while self._peek().type != TokenType.EOF:
            stmts.append(self._parse_stmt())
            self._skip_newlines()
        return ast.Program(line=1, col=1, statements=stmts)

    def parse_expression_only(self) -> ast.Expr:
        self._skip_newlines()
        expr = self._parse_expr()
        self._skip_newlines()
        if self._peek().type != TokenType.EOF:
            tok = self._peek()
            raise ParseError(
                f"Unexpected token {tok.type.name} ({tok.value!r}) in expression",
                line=tok.line,
                col=tok.col,
                filename=self.filename,
            )
        return expr

    # ------------------------------------------------------------------
    # Blocks & Statements
    # ------------------------------------------------------------------

    def _parse_block(self) -> list[ast.Stmt]:
        if self._peek().type != TokenType.NEWLINE:
            # Single-line suite: e.g. `if x: return 1`
            stmt = self._parse_simple_stmt()
            return [stmt]
        self._expect(TokenType.NEWLINE)
        self._skip_newlines()
        self._expect(TokenType.INDENT, "indented block")
        stmts: list[ast.Stmt] = []
        self._skip_newlines()
        while self._peek().type not in (TokenType.DEDENT, TokenType.EOF):
            stmts.append(self._parse_stmt())
            self._skip_newlines()
        self._expect(TokenType.DEDENT, "dedent")
        return stmts

    def _parse_stmt(self) -> ast.Stmt:
        tok = self._peek()
        if tok.type == TokenType.DEF:
            return self._parse_func_def()
        if tok.type == TokenType.STRUCT:
            return self._parse_struct_def()
        if tok.type == TokenType.IF:
            return self._parse_if()
        if tok.type == TokenType.WHILE:
            return self._parse_while()
        if tok.type == TokenType.FOR:
            return self._parse_for()
        if tok.type == TokenType.MATCH:
            return self._parse_match()
        if tok.type == TokenType.TRY:
            return self._parse_try()
        return self._parse_simple_stmt()

    def _parse_simple_stmt(self) -> ast.Stmt:
        tok = self._peek()
        if tok.type == TokenType.CONST:
            stmt = self._parse_var_decl(is_const=True, is_let=False)
        elif tok.type == TokenType.LET:
            stmt = self._parse_var_decl(is_const=False, is_let=True)
        elif tok.type == TokenType.RETURN:
            stmt = self._parse_return()
        elif tok.type == TokenType.BREAK:
            self._advance()
            stmt = ast.BreakStmt(line=tok.line, col=tok.col)
        elif tok.type == TokenType.CONTINUE:
            self._advance()
            stmt = ast.ContinueStmt(line=tok.line, col=tok.col)
        elif tok.type == TokenType.PASS:
            self._advance()
            stmt = ast.PassStmt(line=tok.line, col=tok.col)
        elif tok.type == TokenType.THROW:
            self._advance()
            val = self._parse_expr()
            stmt = ast.ThrowStmt(line=tok.line, col=tok.col, value=val)
        elif tok.type == TokenType.ASSERT:
            self._advance()
            cond = self._parse_expr()
            msg: ast.Expr | None = None
            if self._match(TokenType.COMMA):
                msg = self._parse_expr()
            stmt = ast.AssertStmt(line=tok.line, col=tok.col, condition=cond, message=msg)
        else:
            stmt = self._parse_assign_or_expr()
        self._expect_newline()
        return stmt

    def _parse_type_annotation(self) -> str:
        tok = self._peek()
        if tok.type == TokenType.NONE:
            self._advance()
            return "None"
        if tok.type != TokenType.IDENT:
            raise ParseError(
                f"Expected type name, got {tok.type.name} ({tok.value!r})",
                line=tok.line,
                col=tok.col,
                filename=self.filename,
            )
        name = str(self._advance().value)
        # Support generic syntax like list[int] or dict[str, int]
        if self._match(TokenType.LBRACKET):
            inner: list[str] = [self._parse_type_annotation()]
            while self._match(TokenType.COMMA):
                inner.append(self._parse_type_annotation())
            self._expect(TokenType.RBRACKET)
            name = f"{name}[{', '.join(inner)}]"
        return name

    def _parse_var_decl(self, is_const: bool, is_let: bool) -> ast.VarDeclStmt:
        kw = self._advance()
        name_tok = self._expect(TokenType.IDENT, "variable name")
        type_ann: str | None = None
        if self._match(TokenType.COLON):
            type_ann = self._parse_type_annotation()
        self._expect(TokenType.EQ, "'='")
        val = self._parse_expr()
        return ast.VarDeclStmt(
            line=kw.line,
            col=kw.col,
            name=str(name_tok.value),
            value=val,
            is_const=is_const,
            is_let=is_let,
            type_ann=type_ann,
        )

    def _parse_assign_or_expr(self) -> ast.Stmt:
        # Check typed declaration: `ident: Type = expr`
        if (
            self._peek().type == TokenType.IDENT
            and self._peek(1).type == TokenType.COLON
        ):
            name_tok = self._advance()
            self._advance()  # ':'
            type_ann = self._parse_type_annotation()
            self._expect(TokenType.EQ, "'='")
            val = self._parse_expr()
            return ast.VarDeclStmt(
                line=name_tok.line,
                col=name_tok.col,
                name=str(name_tok.value),
                value=val,
                is_const=False,
                is_let=False,
                type_ann=type_ann,
            )

        expr = self._parse_expr()
        if self._peek().type in _ASSIGN_OPS:
            op_tok = self._advance()
            op = _ASSIGN_OPS[op_tok.type]
            if not isinstance(expr, (ast.IdentExpr, ast.AttrExpr, ast.IndexExpr)):
                raise ParseError(
                    "Invalid assignment target",
                    line=expr.line,
                    col=expr.col,
                    filename=self.filename,
                )
            val = self._parse_expr()
            return ast.AssignStmt(line=expr.line, col=expr.col, target=expr, op=op, value=val)
        return ast.ExprStmt(line=expr.line, col=expr.col, expr=expr)

    def _parse_return(self) -> ast.ReturnStmt:
        tok = self._advance()
        if self._peek().type in (TokenType.NEWLINE, TokenType.EOF, TokenType.DEDENT):
            return ast.ReturnStmt(line=tok.line, col=tok.col, value=None)
        val = self._parse_expr()
        return ast.ReturnStmt(line=tok.line, col=tok.col, value=val)

    def _parse_param_list(self) -> list[ast.Param]:
        params: list[ast.Param] = []
        if self._peek().type == TokenType.RPAREN:
            return params
        while True:
            name_tok = self._expect(TokenType.IDENT, "parameter name")
            type_ann: str | None = None
            default: ast.Expr | None = None
            if self._match(TokenType.COLON):
                type_ann = self._parse_type_annotation()
            if self._match(TokenType.EQ):
                default = self._parse_expr()
            params.append(ast.Param(name=str(name_tok.value), type_ann=type_ann, default=default))
            if not self._match(TokenType.COMMA):
                break
            if self._peek().type == TokenType.RPAREN:
                break
        return params

    def _parse_func_def(self) -> ast.FuncDefStmt:
        tok = self._expect(TokenType.DEF)
        name_tok = self._expect(TokenType.IDENT, "function name")
        self._expect(TokenType.LPAREN)
        params = self._parse_param_list()
        self._expect(TokenType.RPAREN)
        ret_type: str | None = None
        if self._match(TokenType.ARROW):
            ret_type = self._parse_type_annotation()
        self._expect(TokenType.COLON)
        body = self._parse_block()
        return ast.FuncDefStmt(
            line=tok.line,
            col=tok.col,
            name=str(name_tok.value),
            params=params,
            return_type=ret_type,
            body=body,
        )

    def _parse_struct_def(self) -> ast.StructDefStmt:
        tok = self._expect(TokenType.STRUCT)
        name_tok = self._expect(TokenType.IDENT, "struct name")
        self._expect(TokenType.COLON)
        self._expect(TokenType.NEWLINE)
        self._skip_newlines()
        self._expect(TokenType.INDENT, "indented struct body")
        fields: list[ast.StructField] = []
        methods: list[ast.FuncDefStmt] = []
        self._skip_newlines()
        while self._peek().type not in (TokenType.DEDENT, TokenType.EOF):
            if self._peek().type == TokenType.PASS:
                self._advance()
                self._expect_newline()
            elif self._peek().type == TokenType.DEF:
                methods.append(self._parse_func_def())
            else:
                f_tok = self._expect(TokenType.IDENT, "field name")
                type_ann: str | None = None
                default: ast.Expr | None = None
                if self._match(TokenType.COLON):
                    type_ann = self._parse_type_annotation()
                if self._match(TokenType.EQ):
                    default = self._parse_expr()
                self._expect_newline()
                fields.append(
                    ast.StructField(
                        name=str(f_tok.value),
                        type_ann=type_ann,
                        default=default,
                        line=f_tok.line,
                    )
                )
            self._skip_newlines()
        self._expect(TokenType.DEDENT)
        return ast.StructDefStmt(
            line=tok.line,
            col=tok.col,
            name=str(name_tok.value),
            fields=fields,
            methods=methods,
        )

    def _parse_if(self) -> ast.IfStmt:
        tok = self._expect(TokenType.IF)
        cond = self._parse_expr()
        self._expect(TokenType.COLON)
        body = self._parse_block()
        branches = [ast.IfBranch(condition=cond, body=body, line=tok.line)]
        else_body: list[ast.Stmt] = []

        self._skip_newlines()
        while self._peek().type == TokenType.ELIF:
            etok = self._advance()
            econd = self._parse_expr()
            self._expect(TokenType.COLON)
            ebody = self._parse_block()
            branches.append(ast.IfBranch(condition=econd, body=ebody, line=etok.line))
            self._skip_newlines()

        if self._match(TokenType.ELSE):
            self._expect(TokenType.COLON)
            else_body = self._parse_block()

        return ast.IfStmt(line=tok.line, col=tok.col, branches=branches, else_body=else_body)

    def _parse_while(self) -> ast.WhileStmt:
        tok = self._expect(TokenType.WHILE)
        cond = self._parse_expr()
        self._expect(TokenType.COLON)
        body = self._parse_block()
        return ast.WhileStmt(line=tok.line, col=tok.col, condition=cond, body=body)

    def _parse_for(self) -> ast.ForStmt:
        tok = self._expect(TokenType.FOR)
        targets = [str(self._expect(TokenType.IDENT, "loop variable").value)]
        while self._match(TokenType.COMMA):
            targets.append(str(self._expect(TokenType.IDENT, "loop variable").value))
        self._expect(TokenType.IN, "'in'")
        iterable = self._parse_expr()
        self._expect(TokenType.COLON)
        body = self._parse_block()
        return ast.ForStmt(line=tok.line, col=tok.col, targets=targets, iterable=iterable, body=body)

    def _parse_try(self) -> ast.TryCatchStmt:
        tok = self._expect(TokenType.TRY)
        self._expect(TokenType.COLON)
        try_body = self._parse_block()
        self._skip_newlines()
        catch_var: str | None = None
        catch_body: list[ast.Stmt] = []
        finally_body: list[ast.Stmt] = []

        if self._match(TokenType.CATCH):
            if self._peek().type == TokenType.IDENT:
                catch_var = str(self._advance().value)
            self._expect(TokenType.COLON)
            catch_body = self._parse_block()
            self._skip_newlines()

        if self._match(TokenType.FINALLY):
            self._expect(TokenType.COLON)
            finally_body = self._parse_block()

        if not catch_body and not finally_body:
            raise ParseError(
                "try block must have a catch or finally clause",
                line=tok.line,
                col=tok.col,
                filename=self.filename,
            )

        return ast.TryCatchStmt(
            line=tok.line,
            col=tok.col,
            try_body=try_body,
            catch_var=catch_var,
            catch_body=catch_body,
            finally_body=finally_body,
        )

    def _parse_match(self) -> ast.MatchStmt:
        tok = self._expect(TokenType.MATCH)
        subject = self._parse_expr()
        self._expect(TokenType.COLON)
        self._expect(TokenType.NEWLINE)
        self._skip_newlines()
        self._expect(TokenType.INDENT, "indented match cases")
        cases: list[ast.MatchCase] = []
        self._skip_newlines()
        while self._peek().type not in (TokenType.DEDENT, TokenType.EOF):
            ctok = self._expect(TokenType.CASE, "'case'")
            pattern = self._parse_pattern()
            guard: ast.Expr | None = None
            if self._match(TokenType.IF):
                guard = self._parse_expr()
            self._expect(TokenType.COLON)
            body = self._parse_block()
            cases.append(ast.MatchCase(pattern=pattern, guard=guard, body=body, line=ctok.line))
            self._skip_newlines()
        self._expect(TokenType.DEDENT)
        return ast.MatchStmt(line=tok.line, col=tok.col, subject=subject, cases=cases)

    def _parse_pattern(self) -> ast.Pattern:
        first = self._parse_single_pattern()
        if self._peek().type == TokenType.PIPE:
            pats = [first]
            while self._match(TokenType.PIPE):
                pats.append(self._parse_single_pattern())
            return ast.OrPattern(line=first.line, col=first.col, patterns=pats)
        return first

    def _parse_single_pattern(self) -> ast.Pattern:
        tok = self._peek()
        # Negative number literal pattern
        if tok.type == TokenType.MINUS and self._peek(1).type in (TokenType.INT, TokenType.FLOAT):
            self._advance()
            num = self._advance()
            return ast.LiteralPattern(line=tok.line, col=tok.col, value=-num.value)
        if tok.type in (TokenType.INT, TokenType.FLOAT, TokenType.STRING, TokenType.TRUE, TokenType.FALSE, TokenType.NONE):
            self._advance()
            return ast.LiteralPattern(line=tok.line, col=tok.col, value=tok.value)
        if tok.type == TokenType.LBRACKET:
            return self._parse_list_pattern()
        if tok.type == TokenType.IDENT:
            self._advance()
            name = str(tok.value)
            if name == "_":
                return ast.WildcardPattern(line=tok.line, col=tok.col)
            if self._match(TokenType.LPAREN):
                pos_pats: list[ast.Pattern] = []
                kw_pats: list[tuple[str, ast.Pattern]] = []
                if self._peek().type != TokenType.RPAREN:
                    while True:
                        if self._peek().type == TokenType.IDENT and self._peek(1).type == TokenType.EQ:
                            k = str(self._advance().value)
                            self._advance()  # '='
                            kw_pats.append((k, self._parse_pattern()))
                        else:
                            pos_pats.append(self._parse_pattern())
                        if not self._match(TokenType.COMMA):
                            break
                        if self._peek().type == TokenType.RPAREN:
                            break
                self._expect(TokenType.RPAREN)
                return ast.StructPattern(
                    line=tok.line,
                    col=tok.col,
                    struct_name=name,
                    positional=pos_pats,
                    keyword=kw_pats,
                )
            return ast.VarPattern(line=tok.line, col=tok.col, name=name)
        raise ParseError(
            f"Unexpected token in pattern: {tok.type.name} ({tok.value!r})",
            line=tok.line,
            col=tok.col,
            filename=self.filename,
        )

    def _parse_list_pattern(self) -> ast.ListPattern:
        tok = self._expect(TokenType.LBRACKET)
        elements: list[ast.Pattern] = []
        rest_name: str | None = None
        if self._peek().type != TokenType.RBRACKET:
            while True:
                if self._match(TokenType.STAR):
                    r = self._expect(TokenType.IDENT, "rest variable name")
                    rest_name = str(r.value)
                    if self._match(TokenType.COMMA):
                        pass
                    break
                elements.append(self._parse_pattern())
                if not self._match(TokenType.COMMA):
                    break
                if self._peek().type == TokenType.RBRACKET:
                    break
        self._expect(TokenType.RBRACKET)
        return ast.ListPattern(line=tok.line, col=tok.col, elements=elements, rest_name=rest_name)

    # ------------------------------------------------------------------
    # Expressions
    # ------------------------------------------------------------------

    def _parse_expr(self) -> ast.Expr:
        return self._parse_pipe()

    def _parse_pipe(self) -> ast.Expr:
        expr = self._parse_or()
        while self._match(TokenType.PIPE_GT):
            rhs = self._parse_or()
            expr = ast.PipeExpr(line=expr.line, col=expr.col, left=expr, right=rhs)
        return expr

    def _parse_or(self) -> ast.Expr:
        expr = self._parse_and()
        while self._match(TokenType.OR):
            rhs = self._parse_and()
            expr = ast.BinaryExpr(line=expr.line, col=expr.col, op="or", left=expr, right=rhs)
        return expr

    def _parse_and(self) -> ast.Expr:
        expr = self._parse_not()
        while self._match(TokenType.AND):
            rhs = self._parse_not()
            expr = ast.BinaryExpr(line=expr.line, col=expr.col, op="and", left=expr, right=rhs)
        return expr

    def _parse_not(self) -> ast.Expr:
        if tok := self._match(TokenType.NOT):
            operand = self._parse_not()
            return ast.UnaryExpr(line=tok.line, col=tok.col, op="not", operand=operand)
        return self._parse_comparison()

    def _parse_comparison(self) -> ast.Expr:
        expr = self._parse_additive()
        while True:
            tok = self._peek()
            if tok.type in (TokenType.EQ_EQ, TokenType.NOT_EQ, TokenType.LT, TokenType.LTE, TokenType.GT, TokenType.GTE):
                self._advance()
                rhs = self._parse_additive()
                expr = ast.BinaryExpr(line=expr.line, col=expr.col, op=str(tok.value), left=expr, right=rhs)
            elif tok.type == TokenType.IN:
                self._advance()
                rhs = self._parse_additive()
                expr = ast.BinaryExpr(line=expr.line, col=expr.col, op="in", left=expr, right=rhs)
            elif tok.type == TokenType.NOT and self._peek(1).type == TokenType.IN:
                self._advance()
                self._advance()
                rhs = self._parse_additive()
                expr = ast.BinaryExpr(line=expr.line, col=expr.col, op="not in", left=expr, right=rhs)
            else:
                break
        return expr

    def _parse_additive(self) -> ast.Expr:
        expr = self._parse_multiplicative()
        while self._peek().type in (TokenType.PLUS, TokenType.MINUS):
            op = str(self._advance().value)
            rhs = self._parse_multiplicative()
            expr = ast.BinaryExpr(line=expr.line, col=expr.col, op=op, left=expr, right=rhs)
        return expr

    def _parse_multiplicative(self) -> ast.Expr:
        expr = self._parse_unary()
        while self._peek().type in (TokenType.STAR, TokenType.SLASH, TokenType.FLOOR_DIV, TokenType.PERCENT):
            op = str(self._advance().value)
            rhs = self._parse_unary()
            expr = ast.BinaryExpr(line=expr.line, col=expr.col, op=op, left=expr, right=rhs)
        return expr

    def _parse_unary(self) -> ast.Expr:
        if self._peek().type in (TokenType.MINUS, TokenType.PLUS):
            tok = self._advance()
            operand = self._parse_unary()
            return ast.UnaryExpr(line=tok.line, col=tok.col, op=str(tok.value), operand=operand)
        return self._parse_power()

    def _parse_power(self) -> ast.Expr:
        base = self._parse_postfix()
        if self._match(TokenType.POWER):
            exp = self._parse_unary()
            return ast.BinaryExpr(line=base.line, col=base.col, op="**", left=base, right=exp)
        return base

    def _parse_postfix(self) -> ast.Expr:
        expr = self._parse_primary()
        while True:
            if self._match(TokenType.LPAREN):
                args, kwargs = self._parse_call_args()
                self._expect(TokenType.RPAREN)
                expr = ast.CallExpr(line=expr.line, col=expr.col, callee=expr, args=args, kwargs=kwargs)
            elif self._match(TokenType.DOT):
                attr = self._expect(TokenType.IDENT, "attribute name")
                expr = ast.AttrExpr(line=expr.line, col=expr.col, obj=expr, attr=str(attr.value))
            elif self._match(TokenType.LBRACKET):
                expr = self._parse_index_or_slice(expr)
            else:
                break
        return expr

    def _parse_call_args(self) -> tuple[list[ast.Expr], list[tuple[str, ast.Expr]]]:
        args: list[ast.Expr] = []
        kwargs: list[tuple[str, ast.Expr]] = []
        if self._peek().type == TokenType.RPAREN:
            return args, kwargs
        while True:
            if self._peek().type == TokenType.IDENT and self._peek(1).type == TokenType.EQ:
                k = str(self._advance().value)
                self._advance()  # '='
                kwargs.append((k, self._parse_expr()))
            else:
                args.append(self._parse_expr())
            if not self._match(TokenType.COMMA):
                break
            if self._peek().type == TokenType.RPAREN:
                break
        return args, kwargs

    def _parse_index_or_slice(self, obj: ast.Expr) -> ast.Expr:
        start: ast.Expr | None = None
        stop: ast.Expr | None = None
        step: ast.Expr | None = None
        is_slice = False

        if self._peek().type != TokenType.COLON:
            start = self._parse_expr()

        if self._match(TokenType.COLON):
            is_slice = True
            if self._peek().type not in (TokenType.COLON, TokenType.RBRACKET):
                stop = self._parse_expr()
            if self._match(TokenType.COLON):
                if self._peek().type != TokenType.RBRACKET:
                    step = self._parse_expr()

        self._expect(TokenType.RBRACKET)
        if is_slice:
            return ast.SliceExpr(line=obj.line, col=obj.col, obj=obj, start=start, stop=stop, step=step)
        assert start is not None
        return ast.IndexExpr(line=obj.line, col=obj.col, obj=obj, index=start)

    def _parse_primary(self) -> ast.Expr:
        tok = self._peek()

        if tok.type in (TokenType.INT, TokenType.FLOAT, TokenType.STRING, TokenType.TRUE, TokenType.FALSE, TokenType.NONE):
            self._advance()
            return ast.LiteralExpr(line=tok.line, col=tok.col, value=tok.value)

        if tok.type == TokenType.INTERP_STRING:
            self._advance()
            return self._build_interp_string(tok)

        if tok.type == TokenType.IDENT:
            self._advance()
            return ast.IdentExpr(line=tok.line, col=tok.col, name=str(tok.value))

        if tok.type == TokenType.FN:
            return self._parse_lambda()

        if tok.type == TokenType.LPAREN:
            self._advance()
            expr = self._parse_expr()
            self._expect(TokenType.RPAREN)
            return expr

        if tok.type == TokenType.LBRACKET:
            return self._parse_list_literal()

        if tok.type == TokenType.LBRACE:
            return self._parse_dict_literal()

        raise ParseError(
            f"Unexpected token {tok.type.name} ({tok.value!r})",
            line=tok.line,
            col=tok.col,
            filename=self.filename,
        )

    def _build_interp_string(self, tok: Token) -> ast.InterpStringExpr:
        parts: list[str | ast.Expr] = []
        raw_parts: list[tuple[Any, ...]] = tok.value
        for item in raw_parts:
            if item[0] == "str":
                parts.append(str(item[1]))
            else:
                _, expr_src, expr_line, _expr_col = item
                sub_tokens = Lexer(expr_src, filename=self.filename, line_offset=expr_line - 1).tokenize()
                sub_expr = Parser(sub_tokens, filename=self.filename).parse_expression_only()
                parts.append(sub_expr)
        return ast.InterpStringExpr(line=tok.line, col=tok.col, parts=parts)

    def _parse_lambda(self) -> ast.LambdaExpr:
        tok = self._expect(TokenType.FN)
        self._expect(TokenType.LPAREN)
        params = self._parse_param_list()
        self._expect(TokenType.RPAREN)
        ret_type: str | None = None
        if self._match(TokenType.ARROW):
            ret_type = self._parse_type_annotation()
        self._expect(TokenType.FAT_ARROW, "'=>'")
        body = self._parse_expr()
        return ast.LambdaExpr(line=tok.line, col=tok.col, params=params, return_type=ret_type, body=body)

    def _parse_list_literal(self) -> ast.ListExpr:
        tok = self._expect(TokenType.LBRACKET)
        elements: list[ast.Expr] = []
        if self._peek().type != TokenType.RBRACKET:
            while True:
                elements.append(self._parse_expr())
                if not self._match(TokenType.COMMA):
                    break
                if self._peek().type == TokenType.RBRACKET:
                    break
        self._expect(TokenType.RBRACKET)
        return ast.ListExpr(line=tok.line, col=tok.col, elements=elements)

    def _parse_dict_literal(self) -> ast.DictExpr:
        tok = self._expect(TokenType.LBRACE)
        entries: list[tuple[ast.Expr, ast.Expr]] = []
        if self._peek().type != TokenType.RBRACE:
            while True:
                k = self._parse_expr()
                self._expect(TokenType.COLON)
                v = self._parse_expr()
                entries.append((k, v))
                if not self._match(TokenType.COMMA):
                    break
                if self._peek().type == TokenType.RBRACE:
                    break
        self._expect(TokenType.RBRACE)
        return ast.DictExpr(line=tok.line, col=tok.col, entries=entries)


def parse_source(source: str, filename: str = "<stdin>") -> ast.Program:
    """Lex and parse AchillesPY source into an AST Program."""
    tokens = Lexer(source, filename=filename).tokenize()
    return Parser(tokens, filename=filename).parse()
