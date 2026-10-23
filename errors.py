"""Обработка нештатных ситуаций (п. 1.17) — информативные страницы ошибок."""

from flask import render_template, request


def register_errors(app):
    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/error.html",
                               code=404,
                               title="Страница не найдена",
                               message="Запрошенный ресурс не существует или был удалён. "
                                       "Проверьте адрес или вернитесь в каталог данных."), 404

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/error.html",
                               code=403,
                               title="Доступ запрещён",
                               message="У вашей учётной записи недостаточно прав для "
                                       "выполнения этого действия."), 403

    @app.errorhandler(400)
    def bad_request(e):
        return render_template("errors/error.html",
                               code=400,
                               title="Некорректный запрос",
                               message=str(e) or "Запрос содержит некорректные данные."), 400

    @app.errorhandler(500)
    def server_error(e):
        return render_template("errors/error.html",
                               code=500,
                               title="Ошибка сервера",
                               message="Произошла внутренняя ошибка. Попробуйте повторить "
                                       "операцию позже или обратитесь к администратору."), 500

    @app.errorhandler(Exception)
    def generic(e):
        app.logger.error("Unhandled: %s", e)
        return render_template("errors/error.html",
                               code=500,
                               title="Ошибка",
                               message=f"Возникла неожиданная ошибка: {e}"), 500