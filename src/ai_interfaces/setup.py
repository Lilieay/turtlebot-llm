from setuptools import find_packages, setup

setup(
    name='ai_interfaces',
    version='0.2.0',
    packages=find_packages(exclude=['test']),
    install_requires=['websockets>=14,<17'],
    entry_points={
        'console_scripts': [
            'tb3-ws-hub = ai_interfaces.ws_hub:main',
            'tb3-ws = ai_interfaces.cli:main',
        ],
    },
)
