"""Progress goes out another way here."""


class tqdm:
    def __init__(self, it=None, **_):
        self.it = it

    def __iter__(self):
        return iter(self.it)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def update(self, n=1):
        pass
