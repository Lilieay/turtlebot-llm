from setuptools import find_packages, setup

package_name = 'agent_pkg'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    package_data={'agent_pkg.testing.evaluation': ['*.json']},
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml', 'README.md']),
    ],
    install_requires=[
        'setuptools',
        'groq',
        'httpx>=0.28,<1',
        'anyio<4',
        'python-dotenv'
    ],
    zip_safe=True,
    maintainer='lilieay',
    maintainer_email='lilieay@todo.todo',
    description='TODO: Package description',
    license='TODO: License declaration',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'intent_node = agent_pkg.intent_node:main',
            'mock_robot = agent_pkg.testing.mock_robot:main',
            'intent_evaluate = agent_pkg.testing.intent_evaluation:main',
            'text_input_node = agent_pkg.testing.text_input_node:main',
            'subtitle_node = agent_pkg.subtitle_node:main',
            'subtitle_input_node = agent_pkg.testing.subtitle_input_node:main',
        ],
    },
)
