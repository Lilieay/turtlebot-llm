from setuptools import find_packages, setup

package_name = 'vlm_pkg'

setup(
    name=package_name,
    version='0.2.0',
    packages=find_packages(exclude=['test']),
    install_requires=[
        'ai_interfaces',
        'python-dotenv',
        'requests',
        'numpy',
        'opencv-python-headless',
    ],
    zip_safe=True,
    maintainer='lilieay',
    maintainer_email='lilieay@todo.todo',
    description='Qwen Cloud scene publisher over WebSocket transport',
    license='MIT',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'vlm_node = vlm_pkg.vlm__node:main',
        ],
    },
)
