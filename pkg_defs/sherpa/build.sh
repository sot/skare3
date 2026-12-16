export PYTHON_LDFLAGS=" "

$PYTHON -m pip install --prefix=$PREFIX --no-build-isolation --no-deps -vv .

# These headers collide with astropy's extensions and would prevent astropy from building
rm -f $PREFIX/include/wcs*.h
